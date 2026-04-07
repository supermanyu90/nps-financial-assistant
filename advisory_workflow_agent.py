"""
AdvisoryWorkflowAgent — multi-step NPS workflows like portfolio review,
retirement planning, scheme change analysis, etc.
"""

from __future__ import annotations
import json
import time
from datetime import datetime
from agents.base import BaseAgent

WORKFLOW_TEMPLATES = {
    "portfolio_review": {
        "name": "Complete Portfolio Review",
        "description": "Review portfolio allocation, check fund performance, and assess alignment with age/risk profile.",
        "steps": [
            {"tool": "get_user_profile", "description": "Load subscriber profile"},
            {"tool": "get_user_portfolio", "description": "Load current portfolio allocation"},
            {"tool": "get_fund_performance", "description": "Fetch current fund performance"},
            {"tool": "get_latest_circulars", "description": "Check for recent scheme changes"},
        ],
    },
    "retirement_planning": {
        "name": "Retirement Planning Review",
        "description": "Project retirement corpus, calculate tax benefits, and review annuity options.",
        "steps": [
            {"tool": "get_user_profile", "description": "Load subscriber profile"},
            {"tool": "calculate_retirement_projection", "description": "Project retirement corpus"},
            {"tool": "calculate_tax_benefit", "description": "Calculate tax savings"},
            {"tool": "search_knowledge", "description": "Fetch annuity options info"},
        ],
    },
    "scheme_change_impact": {
        "name": "Scheme Change Impact Analysis",
        "description": "Analyse recent PFRDA circulars and their impact on your portfolio.",
        "steps": [
            {"tool": "get_latest_circulars", "description": "Fetch recent circulars"},
            {"tool": "get_user_portfolio", "description": "Load current portfolio"},
            {"tool": "compare_funds", "description": "Compare fund performance"},
        ],
    },
    "new_subscriber_guide": {
        "name": "New Subscriber Onboarding",
        "description": "Complete guide for new NPS subscribers: scheme options, PFM comparison, tax benefits.",
        "steps": [
            {"tool": "search_knowledge", "description": "Explain NPS account types"},
            {"tool": "search_knowledge", "description": "Explain investment choices"},
            {"tool": "compare_funds", "description": "Compare PFM performance"},
            {"tool": "calculate_tax_benefit", "description": "Show tax benefits"},
        ],
    },
}


class AdvisoryWorkflowAgent(BaseAgent):
    name = "advisory_workflow_agent"
    system_prompt = (
        "You are an NPS advisory workflow specialist. You run multi-step analysis workflows "
        "that combine portfolio data, fund performance, regulatory updates, and projections "
        "into comprehensive reviews. Always present as educational analysis, not personal advice. "
        "Include the regulatory disclaimer."
    )

    async def process(self, message: str, entities: dict = None, session_id: str = "") -> dict:
        entities = entities or {}
        intent = entities.get("_intent", "")
        actions, t0 = [], time.time()

        try:
            if intent in ("run_workflow", "portfolio_review", "retirement_projection"):
                wf_name = self._match_workflow(message, entities)
                if wf_name and wf_name in WORKFLOW_TEMPLATES:
                    response, actions = await self._execute_workflow(
                        WORKFLOW_TEMPLATES[wf_name], entities, session_id, message)
                else:
                    response = self._list_workflows()
                    actions.append("listed_workflows")

            elif intent == "list_workflows":
                response = self._list_workflows()
                actions.append("listed_workflows")

            else:
                wf_name = self._match_workflow(message, entities)
                if wf_name:
                    response, actions = await self._execute_workflow(
                        WORKFLOW_TEMPLATES[wf_name], entities, session_id, message)
                else:
                    response = self._list_workflows()
                    actions.append("listed_workflows")

        except Exception as exc:
            response = f"Sorry, error running workflow: {exc}"
            actions.append(f"error:{exc}")

        await self._log(session_id, intent or "workflow_query", message, response[:500],
                        int((time.time() - t0) * 1000))
        return {"response": response, "actions_taken": actions}

    def _match_workflow(self, message: str, entities: dict) -> str:
        msg_lower = message.lower()
        query = entities.get("query", entities.get("title", "")).lower()
        combined = msg_lower + " " + query

        if any(w in combined for w in ("portfolio review", "review portfolio", "portfolio analysis", "check portfolio")):
            return "portfolio_review"
        if any(w in combined for w in ("retirement", "project", "corpus", "pension estimate")):
            return "retirement_planning"
        if any(w in combined for w in ("scheme change", "circular impact", "recent changes", "what changed")):
            return "scheme_change_impact"
        if any(w in combined for w in ("new subscriber", "onboard", "getting started", "new to nps", "beginner")):
            return "new_subscriber_guide"
        return ""

    async def _execute_workflow(self, workflow: dict, entities: dict, session_id: str, message: str):
        actions = []
        step_results = []
        lines = [f"🔄 Running: **{workflow['name']}**\n"]

        for i, step in enumerate(workflow.get("steps", [])):
            tool_name = step["tool"]
            desc = step.get("description", tool_name)
            lines.append(f"  Step {i+1}: {desc}")

            try:
                args = self._build_args(tool_name, entities)
                result = await self.tools.call(tool_name, **args)
                step_results.append({"step": i, "tool": tool_name, "data": result})
                actions.append(f"workflow_step:{tool_name}")
                lines.append("    ✅ Complete")
            except Exception as exc:
                lines.append(f"    ❌ Failed: {exc}")
                step_results.append({"step": i, "tool": tool_name, "error": str(exc)})

        # Synthesise results via LLM
        lines.append("\n📊 Analysis:\n")
        synthesis = await self._synthesise(workflow["name"], step_results, message)
        lines.append(synthesis)

        return "\n".join(lines), actions

    def _build_args(self, tool_name: str, entities: dict) -> dict:
        if tool_name == "get_user_profile":
            return {"user_id": entities.get("user_id", "user_demo")}
        elif tool_name == "get_user_portfolio":
            return {"user_id": entities.get("user_id", "user_demo")}
        elif tool_name == "get_fund_performance":
            return {"pfm_name": entities.get("pfm_name", ""), "scheme_type": entities.get("scheme_type", "")}
        elif tool_name == "get_latest_circulars":
            return {"category": entities.get("category"), "limit": 5}
        elif tool_name == "compare_funds":
            return {"scheme_type": entities.get("scheme_type", "E")}
        elif tool_name == "calculate_retirement_projection":
            return {
                "current_age": entities.get("age", 32),
                "monthly_contribution": entities.get("amount", 5000),
            }
        elif tool_name == "calculate_tax_benefit":
            return {
                "annual_basic_salary": entities.get("amount", 1200000),
                "employee_contribution": 60000,
            }
        elif tool_name == "search_knowledge":
            return {"query": entities.get("query", "NPS rules account types")}
        return {}

    async def _synthesise(self, wf_name: str, results: list, message: str) -> str:
        summary = []
        for r in results:
            data = r.get("data")
            if isinstance(data, dict):
                summary.append(json.dumps(data, default=str)[:500])
            elif isinstance(data, list):
                summary.append(json.dumps(data[:3], default=str)[:500])

        prompt = (
            f"Synthesise these results from the '{wf_name}' workflow into a clear, "
            f"actionable summary for the NPS subscriber:\n\n"
            f"Data collected:\n{chr(10).join(summary)}\n\n"
            f"User's original request: {message}\n\n"
            "Provide key observations, highlight important findings, and note any action items. "
            "This is educational analysis, not investment advice. Use ₹ for Indian Rupee values. "
            "End with a reminder to consult a PFRDA-registered advisor."
        )
        result = await self._call_llm(prompt)
        return result.get("text", "Workflow completed. Please review the individual step results above.")

    def _list_workflows(self) -> str:
        lines = ["📋 Available NPS Workflows:\n"]
        for key, wf in WORKFLOW_TEMPLATES.items():
            lines.append(f"  🔄 **{wf['name']}**")
            lines.append(f"     {wf['description']}")
            lines.append(f"     Steps: {len(wf['steps'])}\n")
        lines.append("Try: 'Run portfolio review' or 'Run retirement planning'")
        return "\n".join(lines)
