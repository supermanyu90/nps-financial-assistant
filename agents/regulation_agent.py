"""
RegulationAgent — tracks PFRDA circulars, scheme changes, and regulatory updates.
"""

from __future__ import annotations
import json
import time
from agents.base import BaseAgent

IMPACT_EMOJI = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}


class RegulationAgent(BaseAgent):
    name = "regulation_agent"
    system_prompt = (
        "You are an NPS regulatory specialist. You track PFRDA circulars, scheme changes, "
        "and policy updates. When explaining a circular, provide: what changed, who is affected, "
        "effective date, and practical implications. Be factual and precise."
    )

    async def process(self, message: str, entities: dict = None, session_id: str = "") -> dict:
        entities = entities or {}
        intent = entities.get("_intent", "")
        actions, t0 = [], time.time()

        try:
            if intent == "get_circulars":
                result = await self.tools.call(
                    "get_latest_circulars",
                    category=entities.get("category"),
                    limit=entities.get("limit", 5),
                )
                actions.append(f"fetched_circulars:{len(result)}")
                response = self._format_circulars(result)

            elif intent == "search_circulars":
                query = entities.get("query", message)
                result = await self.tools.call("search_circulars", query=query)
                actions.append(f"searched_circulars:{query}")
                response = self._format_circulars(result, query=query)

            elif intent == "circular_impact":
                query = entities.get("query", message)
                circulars = await self.tools.call("search_circulars", query=query)
                if circulars:
                    response = await self._analyse_impact(circulars, message)
                else:
                    response = "No relevant circulars found for that topic."
                actions.append("circular_impact_analysis")

            elif intent in ("nps_vatsalya",):
                circulars = await self.tools.call("get_latest_circulars", category="vatsalya")
                kb = await self.tools.call("search_knowledge", query="vatsalya")
                response = await self._explain_topic(circulars, kb, message, "NPS Vatsalya")
                actions.append("vatsalya_query")

            elif intent in ("atal_pension",):
                circulars = await self.tools.call("get_latest_circulars", category="atal")
                kb = await self.tools.call("search_knowledge", query="atal pension")
                response = await self._explain_topic(circulars, kb, message, "Atal Pension Yojana")
                actions.append("atal_query")

            else:
                circulars = await self.tools.call("get_latest_circulars", limit=3)
                prompt = (
                    f"User question about NPS regulations: {message}\n"
                    f"Recent circulars: {json.dumps([c.get('title', '') for c in circulars])}\n"
                    f"Entities: {json.dumps(entities)}"
                )
                llm_resp = await self._call_llm(prompt)
                response = llm_resp.get("text", "I can help with PFRDA circulars and regulatory updates.")
                actions.append("llm_fallback")

        except Exception as exc:
            response = f"Sorry, error fetching regulatory data: {exc}"
            actions.append(f"error:{exc}")

        await self._log(session_id, intent or "regulation_query", message, response[:500],
                        int((time.time() - t0) * 1000))
        return {"response": response, "actions_taken": actions}

    def _format_circulars(self, circulars: list, query: str = None) -> str:
        if not circulars:
            return f"No circulars found{' for: ' + query if query else ''}."
        header = f"Search results for '{query}'" if query else "Latest PFRDA Circulars"
        lines = [f"📋 {header}:\n"]
        for c in circulars:
            emoji = IMPACT_EMOJI.get(c.get("impact_level", "low"), "⚪")
            lines.append(f"  {emoji} [{c.get('impact_level', 'low').upper()}] {c.get('circular_number', '')}")
            lines.append(f"     {c.get('title', '')}")
            lines.append(f"     Published: {c.get('published_date', 'N/A')} | "
                         f"Effective: {c.get('effective_date', 'N/A')}")
            summary = c.get("summary", "")
            if summary:
                lines.append(f"     Summary: {summary[:200]}{'…' if len(summary) > 200 else ''}")
            lines.append("")
        return "\n".join(lines)

    async def _analyse_impact(self, circulars: list, message: str) -> str:
        context = json.dumps([{"title": c["title"], "summary": c.get("summary", ""),
                               "impact": c.get("impact_level", ""), "effective": c.get("effective_date", "")}
                              for c in circulars[:3]], default=str)
        prompt = (
            f"Analyse the impact of these PFRDA circulars on NPS subscribers:\n{context}\n"
            f"User question: {message}\n"
            "Explain: 1) What changed 2) Who is affected 3) When it takes effect "
            "4) Practical implications for subscribers. Be factual."
        )
        result = await self._call_llm(prompt)
        return result.get("text", "Unable to analyse impact at this time.")

    async def _explain_topic(self, circulars: list, kb: list, message: str, topic: str) -> str:
        context = {
            "recent_circulars": [{"title": c["title"], "summary": c.get("summary", "")} for c in circulars[:3]],
            "knowledge_base": [{"topic": k["topic"], "content": k.get("content", "")[:300]} for k in kb[:3]],
        }
        prompt = (
            f"Explain {topic} based on this information:\n{json.dumps(context, default=str)}\n"
            f"User question: {message}\n"
            "Include recent updates/circulars if relevant. Be comprehensive but concise."
        )
        result = await self._call_llm(prompt)
        return result.get("text", f"I can help with information about {topic}.")
