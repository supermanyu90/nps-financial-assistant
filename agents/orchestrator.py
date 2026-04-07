"""
NPS Orchestrator — primary coordinating agent with compliance guardrails.
"""

from __future__ import annotations
import json
import logging
import time
from config.settings import Settings
from models.database import DatabaseManager
from utils.gemini_client import GeminiClient
from mcp.tools import MCPToolRegistry, register_nps_tools
from agents.base import BaseAgent
from agents.portfolio_agent import PortfolioAgent
from agents.regulation_agent import RegulationAgent
from agents.knowledge_agent import KnowledgeAgent
from agents.advisory_workflow_agent import AdvisoryWorkflowAgent

logger = logging.getLogger("nps.orchestrator")

INTENT_ROUTING = {
    # Portfolio agent
    "check_nav": "portfolio", "fund_performance": "portfolio", "compare_funds": "portfolio",
    "portfolio_review": "portfolio", "retirement_projection": "portfolio",
    "rebalance_suggestion": "portfolio", "tax_benefits": "portfolio",
    "check_profile": "portfolio", "update_profile": "portfolio",
    # Regulation agent
    "get_circulars": "regulation", "search_circulars": "regulation",
    "circular_impact": "regulation", "nps_vatsalya": "regulation", "atal_pension": "regulation",
    # Knowledge agent
    "explain_rules": "knowledge", "withdrawal_rules": "knowledge",
    "annuity_info": "knowledge", "scheme_explanation": "knowledge", "choosing_pfm": "knowledge",
    # Workflow agent
    "run_workflow": "workflow", "list_workflows": "workflow",
    # Alert
    "set_alert": "portfolio", "list_alerts": "portfolio",
}

# Intents that should include the compliance disclaimer
DISCLAIMER_INTENTS = {
    "portfolio_review", "rebalance_suggestion", "retirement_projection",
    "compare_funds", "fund_performance", "choosing_pfm", "run_workflow",
    "tax_benefits",
}


class OrchestratorAgent:
    def __init__(self, db: DatabaseManager, settings: Settings):
        self.db = db
        self.settings = settings
        self.llm = GeminiClient(api_key=settings.gemini_api_key, model=settings.gemini_model)
        self.tool_registry = MCPToolRegistry()
        self.sub_agents: dict[str, BaseAgent] = {}

    async def initialise(self):
        register_nps_tools(self.tool_registry, self.db)
        self.sub_agents["portfolio"] = PortfolioAgent(self.db, self.llm, self.tool_registry)
        self.sub_agents["regulation"] = RegulationAgent(self.db, self.llm, self.tool_registry)
        self.sub_agents["knowledge"] = KnowledgeAgent(self.db, self.llm, self.tool_registry)
        self.sub_agents["workflow"] = AdvisoryWorkflowAgent(self.db, self.llm, self.tool_registry)
        logger.info("NPS Orchestrator ready: %d agents, %d tools",
                     len(self.sub_agents), len(self.tool_registry.tool_names))

    async def process(self, message: str, session_id: str = "") -> dict:
        t0 = time.time()
        agents_used = ["orchestrator"]
        all_actions = []

        classification = await self.llm.classify_intent(message)
        intent = classification.get("intent", "general_query")
        entities = classification.get("entities", {})
        confidence = classification.get("confidence", 0.0)

        logger.info("NPS Intent: %s (%.2f) | Entities: %s", intent, confidence, json.dumps(entities)[:200])
        all_actions.append(f"classified:{intent}")

        if intent in ("greeting", "help"):
            response = self._handle_meta(intent)
        elif intent == "general_query":
            response = await self._handle_general(message, entities, session_id)
            agents_used.append("llm")
        else:
            agent_key = INTENT_ROUTING.get(intent)
            if agent_key and agent_key in self.sub_agents:
                agent = self.sub_agents[agent_key]
                entities["_intent"] = intent
                result = await agent.process(message, entities=entities, session_id=session_id)
                response = result["response"]
                all_actions.extend(result.get("actions_taken", []))
                agents_used.append(agent.name)
            else:
                response = await self._handle_general(message, entities, session_id)
                agents_used.append("llm_fallback")

        # Compliance guardrail: append disclaimer for advisory-adjacent intents
        if intent in DISCLAIMER_INTENTS:
            response += f"\n\n⚠️ {self.settings.disclaimer}"

        duration = int((time.time() - t0) * 1000)
        await self.db.log_agent_action(session_id, "orchestrator", f"route:{intent}",
                                        message[:500], response[:500], duration)

        return {
            "response": response,
            "agents_used": agents_used,
            "actions_taken": all_actions,
            "intent": intent,
            "confidence": confidence,
        }

    def _handle_meta(self, intent: str) -> str:
        if intent == "greeting":
            return (
                "🏦 Namaste! I'm your NPS Financial Assistant.\n\n"
                "I can help you with:\n"
                "  📊 **Fund Performance** — NAVs, returns, PFM comparisons\n"
                "  📋 **Regulatory Updates** — PFRDA circulars, scheme changes\n"
                "  📚 **NPS Knowledge** — Rules, tax benefits, withdrawal policies\n"
                "  🎯 **Portfolio Analysis** — Allocation review, retirement projections\n"
                "  🔄 **Advisory Workflows** — Complete portfolio review, retirement planning\n\n"
                "What would you like to know about your NPS?"
            )
        return (
            "Here's what I can help with:\n\n"
            "**Fund Data:**\n"
            "  • 'Show latest NAVs for SBI'\n"
            "  • 'Compare equity fund performance across PFMs'\n"
            "  • 'How is HDFC Scheme E performing?'\n\n"
            "**Regulatory:**\n"
            "  • 'Show latest PFRDA circulars'\n"
            "  • 'What changed in NPS recently?'\n"
            "  • 'Tell me about NPS Vatsalya'\n\n"
            "**Knowledge:**\n"
            "  • 'Explain NPS tax benefits'\n"
            "  • 'What are the withdrawal rules?'\n"
            "  • 'How do I choose a PFM?'\n\n"
            "**Analysis:**\n"
            "  • 'Review my portfolio'\n"
            "  • 'Project my retirement corpus'\n"
            "  • 'Calculate my NPS tax saving'\n"
            "  • 'Run portfolio review workflow'"
        )

    async def _handle_general(self, message: str, entities: dict, session_id: str) -> str:
        profile = await self.db.get_user_profile()
        circulars = await self.db.get_latest_circulars(limit=3)
        context = (
            f"User profile: age={profile.get('age')}, PFM={profile.get('current_pfm')}, "
            f"risk={profile.get('risk_profile')}, corpus=₹{profile.get('total_corpus', 0):,.0f}\n"
            f"Recent circulars: {json.dumps([c['title'] for c in circulars])}"
            if profile else "No user profile available."
        )
        system = (
            "You are an NPS pension assistant. Answer the user's question using context. "
            "Be informational, not advisory. Suggest specific commands they can try.\n\n"
            f"Context:\n{context}"
        )
        result = await self.llm.generate(message, system_instruction=system)
        return result.get("text", "I'm your NPS assistant. Try asking about NAVs, circulars, tax benefits, or your portfolio.")
