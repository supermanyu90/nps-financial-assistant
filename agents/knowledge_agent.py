"""
KnowledgeAgent — NPS rules, tax benefits, withdrawal policies, annuity options, FAQ.
"""

from __future__ import annotations
import json
import time
from agents.base import BaseAgent


class KnowledgeAgent(BaseAgent):
    name = "knowledge_agent"
    system_prompt = (
        "You are an NPS knowledge specialist. You explain NPS rules, tax benefits, "
        "withdrawal policies, annuity options, scheme types, and answer FAQs. "
        "Always be accurate and cite specific sections (80CCD, etc.) when relevant. "
        "Frame information educationally — never as personal advice."
    )

    async def process(self, message: str, entities: dict = None, session_id: str = "") -> dict:
        entities = entities or {}
        intent = entities.get("_intent", "")
        actions, t0 = [], time.time()

        try:
            if intent == "tax_benefits":
                kb = await self.tools.call("search_knowledge", query="tax 80CCD", category="tax")
                actions.append("tax_kb_search")
                response = await self._answer_from_kb(kb, message, "NPS tax benefits")

            elif intent == "withdrawal_rules":
                kb = await self.tools.call("search_knowledge", query="withdrawal exit", category="withdrawal")
                actions.append("withdrawal_kb_search")
                response = await self._answer_from_kb(kb, message, "NPS withdrawal rules")

            elif intent == "annuity_info":
                kb = await self.tools.call("search_knowledge", query="annuity pension", category="annuity")
                actions.append("annuity_kb_search")
                response = await self._answer_from_kb(kb, message, "annuity options")

            elif intent == "scheme_explanation":
                kb = await self.tools.call("search_knowledge", query="scheme equity corporate government", category="schemes")
                actions.append("scheme_kb_search")
                response = await self._answer_from_kb(kb, message, "NPS scheme types")

            elif intent == "choosing_pfm":
                kb = await self.tools.call("search_knowledge", query="choosing pension fund manager", category="faq")
                perf = await self.tools.call("compare_funds", scheme_type="E")
                actions.append("pfm_guidance")
                response = await self._answer_pfm_choice(kb, perf, message)

            elif intent == "explain_rules":
                query = entities.get("query", message)
                kb = await self.tools.call("search_knowledge", query=query)
                actions.append(f"rules_search:{query}")
                response = await self._answer_from_kb(kb, message, "NPS rules")

            else:
                query = entities.get("query", message)
                kb = await self.tools.call("search_knowledge", query=query)
                if kb:
                    response = await self._answer_from_kb(kb, message, "NPS")
                else:
                    llm_resp = await self._call_llm(f"NPS knowledge question: {message}")
                    response = llm_resp.get("text", "I can help with NPS rules, tax, withdrawal, and annuity information.")
                actions.append("general_kb_search")

        except Exception as exc:
            response = f"Sorry, error accessing knowledge base: {exc}"
            actions.append(f"error:{exc}")

        await self._log(session_id, intent or "knowledge_query", message, response[:500],
                        int((time.time() - t0) * 1000))
        return {"response": response, "actions_taken": actions}

    async def _answer_from_kb(self, kb_results: list, message: str, topic: str) -> str:
        if not kb_results:
            prompt = f"Answer this NPS question from your knowledge: {message}"
        else:
            context = "\n\n".join([
                f"**{k['topic']}**\n{k.get('content', '')}" for k in kb_results[:3]
            ])
            prompt = (
                f"Using this reference information about {topic}:\n\n{context}\n\n"
                f"Answer the user's question: {message}\n\n"
                "Be accurate, cite specific sections/rules when relevant, and keep it educational."
            )
        result = await self._call_llm(prompt)
        return result.get("text", f"I couldn't find specific information about that. Try asking about NPS rules, tax benefits, or withdrawal policies.")

    async def _answer_pfm_choice(self, kb: list, performance: list, message: str) -> str:
        kb_text = "\n".join([k.get("content", "") for k in kb[:2]])
        perf_text = "\n".join([
            f"{p['pfm_name']}: 1Y={p['return_1y']}%, 3Y={p['return_3y']}%, 5Y={p['return_5y']}%"
            for p in performance[:5]
        ])
        prompt = (
            f"Using this information about choosing an NPS PFM:\n\n"
            f"Knowledge base:\n{kb_text}\n\n"
            f"Current Scheme E performance:\n{perf_text}\n\n"
            f"User question: {message}\n\n"
            "Present the information factually. Mention performance data but emphasise that past "
            "performance doesn't guarantee future returns. This is educational, not advice."
        )
        result = await self._call_llm(prompt)
        return result.get("text", "I can share information about choosing a PFM based on historical performance data.")
