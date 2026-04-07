"""
NPS MCP Tools — domain-specific tools for the pension assistant.

Categories: nav, performance, circular, knowledge, portfolio, projection
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from typing import Any, Callable, Awaitable, Optional

logger = logging.getLogger("nps.mcp")


@dataclass
class MCPTool:
    name: str
    description: str
    parameters: dict
    handler: Callable[..., Awaitable[Any]]
    category: str = "general"


class MCPToolRegistry:
    def __init__(self):
        self._tools: dict[str, MCPTool] = {}

    def register(self, tool: MCPTool):
        self._tools[tool.name] = tool
        logger.info("Registered NPS tool: %s [%s]", tool.name, tool.category)

    def get(self, name: str) -> Optional[MCPTool]:
        return self._tools.get(name)

    def list_tools(self, category: str = None) -> list[MCPTool]:
        tools = list(self._tools.values())
        if category:
            tools = [t for t in tools if t.category == category]
        return tools

    def list_tool_schemas(self, category: str = None) -> list[dict]:
        return [{"name": t.name, "description": t.description, "parameters": t.parameters}
                for t in self.list_tools(category)]

    async def call(self, name: str, **kwargs) -> Any:
        tool = self._tools.get(name)
        if not tool:
            raise ValueError(f"Unknown tool: {name}")
        logger.info("Calling NPS tool: %s", name)
        return await tool.handler(**kwargs)

    @property
    def tool_names(self) -> list[str]:
        return list(self._tools.keys())


# ======================================================================
# Register all NPS tools
# ======================================================================
def register_nps_tools(registry: MCPToolRegistry, db) -> None:

    # --- NAV Tools --------------------------------------------------------
    registry.register(MCPTool(
        name="fetch_latest_navs",
        description="Fetch latest NAV data for NPS schemes. Optionally filter by PFM or scheme type.",
        parameters={"type": "object", "properties": {
            "pfm_name": {"type": "string", "description": "PFM short name: SBI, LIC, HDFC, ICICI, Kotak, UTI, ABSL, Tata"},
            "scheme_type": {"type": "string", "enum": ["E", "C", "G", "A"], "description": "Scheme type"},
        }},
        handler=_make_fetch_navs(db), category="nav",
    ))

    registry.register(MCPTool(
        name="get_nav_history",
        description="Get historical NAV data for a specific PFM and scheme.",
        parameters={"type": "object", "properties": {
            "pfm_name": {"type": "string"},
            "scheme_type": {"type": "string", "enum": ["E", "C", "G", "A"]},
            "days": {"type": "integer", "description": "Number of days of history"},
        }, "required": ["pfm_name", "scheme_type"]},
        handler=_make_nav_history(db), category="nav",
    ))

    # --- Performance Tools ------------------------------------------------
    registry.register(MCPTool(
        name="get_fund_performance",
        description="Get return percentages (1M, 3M, 6M, 1Y, 3Y, 5Y) for NPS funds.",
        parameters={"type": "object", "properties": {
            "pfm_name": {"type": "string"},
            "scheme_type": {"type": "string", "enum": ["E", "C", "G", "A"]},
        }},
        handler=_make_fund_perf(db), category="performance",
    ))

    registry.register(MCPTool(
        name="compare_funds",
        description="Compare performance across multiple PFMs for a given scheme type.",
        parameters={"type": "object", "properties": {
            "scheme_type": {"type": "string", "enum": ["E", "C", "G", "A"], "description": "Scheme to compare"},
        }, "required": ["scheme_type"]},
        handler=_make_compare_funds(db), category="performance",
    ))

    registry.register(MCPTool(
        name="list_pfms",
        description="List all active Pension Fund Managers with AUM data.",
        parameters={"type": "object", "properties": {}},
        handler=_make_list_pfms(db), category="performance",
    ))

    # --- Regulatory Tools -------------------------------------------------
    registry.register(MCPTool(
        name="get_latest_circulars",
        description="Get latest PFRDA circulars and regulatory updates.",
        parameters={"type": "object", "properties": {
            "category": {"type": "string", "enum": [
                "general", "scheme_change", "regulatory", "tax",
                "withdrawal", "contribution", "vatsalya", "atal"]},
            "limit": {"type": "integer"},
        }},
        handler=_make_get_circulars(db), category="circular",
    ))

    registry.register(MCPTool(
        name="search_circulars",
        description="Search PFRDA circulars by keyword.",
        parameters={"type": "object", "properties": {
            "query": {"type": "string", "description": "Search keywords"},
        }, "required": ["query"]},
        handler=_make_search_circulars(db), category="circular",
    ))

    # --- Knowledge Base Tools ---------------------------------------------
    registry.register(MCPTool(
        name="search_knowledge",
        description="Search the NPS knowledge base for rules, tax info, withdrawal policies, etc.",
        parameters={"type": "object", "properties": {
            "query": {"type": "string"},
            "category": {"type": "string", "enum": [
                "rules", "tax", "withdrawal", "annuity", "schemes",
                "contribution", "portability", "vatsalya", "atal", "faq"]},
        }, "required": ["query"]},
        handler=_make_search_kb(db), category="knowledge",
    ))

    registry.register(MCPTool(
        name="get_knowledge_by_category",
        description="Get all knowledge base articles in a category.",
        parameters={"type": "object", "properties": {
            "category": {"type": "string", "enum": [
                "rules", "tax", "withdrawal", "annuity", "schemes",
                "contribution", "portability", "vatsalya", "atal", "faq"]},
        }, "required": ["category"]},
        handler=_make_kb_by_category(db), category="knowledge",
    ))

    # --- Portfolio Tools --------------------------------------------------
    registry.register(MCPTool(
        name="get_user_portfolio",
        description="Get the user's current NPS portfolio allocation and values.",
        parameters={"type": "object", "properties": {
            "user_id": {"type": "string"},
        }},
        handler=_make_get_portfolio(db), category="portfolio",
    ))

    registry.register(MCPTool(
        name="get_user_profile",
        description="Get the user's NPS subscriber profile (age, PFM, risk profile, contributions).",
        parameters={"type": "object", "properties": {
            "user_id": {"type": "string"},
        }},
        handler=_make_get_profile(db), category="portfolio",
    ))

    registry.register(MCPTool(
        name="update_user_profile",
        description="Update user profile (age, risk_profile, monthly_contribution, etc.).",
        parameters={"type": "object", "properties": {
            "user_id": {"type": "string"},
            "age": {"type": "integer"},
            "risk_profile": {"type": "string", "enum": ["conservative", "moderate", "aggressive"]},
            "monthly_contribution": {"type": "number"},
            "current_pfm": {"type": "string"},
            "investment_choice": {"type": "string", "enum": ["auto", "active"]},
        }},
        handler=_make_update_profile(db), category="portfolio",
    ))

    # --- Projection Tools -------------------------------------------------
    registry.register(MCPTool(
        name="calculate_retirement_projection",
        description="Project retirement corpus based on current contributions, age, and expected returns.",
        parameters={"type": "object", "properties": {
            "current_age": {"type": "integer"},
            "retirement_age": {"type": "integer"},
            "monthly_contribution": {"type": "number"},
            "current_corpus": {"type": "number"},
            "expected_return_pct": {"type": "number", "description": "Expected annual return %"},
            "annual_increment_pct": {"type": "number", "description": "Annual contribution increase %"},
        }, "required": ["current_age", "monthly_contribution"]},
        handler=_make_projection(), category="projection",
    ))

    registry.register(MCPTool(
        name="calculate_tax_benefit",
        description="Calculate NPS tax deduction under 80CCD(1), 80CCD(1B), and 80CCD(2).",
        parameters={"type": "object", "properties": {
            "annual_basic_salary": {"type": "number"},
            "employee_contribution": {"type": "number", "description": "Annual own contribution"},
            "employer_contribution": {"type": "number", "description": "Annual employer contribution"},
            "tax_bracket_pct": {"type": "number", "description": "Marginal tax rate %"},
        }, "required": ["annual_basic_salary", "employee_contribution"]},
        handler=_make_tax_calc(), category="projection",
    ))

    # --- Alert Tools ------------------------------------------------------
    registry.register(MCPTool(
        name="set_alert",
        description="Set up an alert for NAV changes, circulars, or rebalancing reminders.",
        parameters={"type": "object", "properties": {
            "user_id": {"type": "string"},
            "alert_type": {"type": "string", "enum": [
                "nav_threshold", "circular_update", "performance_drop",
                "rebalance_due", "contribution_reminder"]},
            "condition": {"type": "string", "description": "JSON condition"},
        }, "required": ["alert_type"]},
        handler=_make_set_alert(db), category="alert",
    ))

    registry.register(MCPTool(
        name="list_alerts",
        description="List user's active alerts.",
        parameters={"type": "object", "properties": {"user_id": {"type": "string"}}},
        handler=_make_list_alerts(db), category="alert",
    ))

    logger.info("Registered %d NPS MCP tools", len(registry.tool_names))


# ======================================================================
# Handler factories
# ======================================================================
PFM_MAP = {
    "sbi": "pfm_sbi", "lic": "pfm_lic", "uti": "pfm_uti",
    "hdfc": "pfm_hdfc", "icici": "pfm_icici", "kotak": "pfm_kotak",
    "absl": "pfm_birla", "aditya birla": "pfm_birla", "birla": "pfm_birla",
    "tata": "pfm_tata",
}

def _resolve_pfm(name: str) -> str:
    if not name:
        return ""
    key = name.lower().strip()
    return PFM_MAP.get(key, key if key.startswith("pfm_") else "")


def _make_fetch_navs(db):
    async def handler(**kw):
        pfm_id = _resolve_pfm(kw.get("pfm_name", ""))
        return await db.get_latest_navs(pfm_id=pfm_id or None, scheme_type=kw.get("scheme_type"))
    return handler

def _make_nav_history(db):
    async def handler(**kw):
        pfm_id = _resolve_pfm(kw.get("pfm_name", ""))
        if not pfm_id:
            return {"error": "PFM name required"}
        return await db.get_nav_history(pfm_id, kw.get("scheme_type", "E"), kw.get("days", 30))
    return handler

def _make_fund_perf(db):
    async def handler(**kw):
        pfm_id = _resolve_pfm(kw.get("pfm_name", ""))
        return await db.get_fund_performance(pfm_id=pfm_id or None, scheme_type=kw.get("scheme_type"))
    return handler

def _make_compare_funds(db):
    async def handler(**kw):
        return await db.get_fund_performance(scheme_type=kw.get("scheme_type", "E"))
    return handler

def _make_list_pfms(db):
    async def handler(**kw):
        return await db.list_pfms()
    return handler

def _make_get_circulars(db):
    async def handler(**kw):
        return await db.get_latest_circulars(category=kw.get("category"), limit=kw.get("limit", 10))
    return handler

def _make_search_circulars(db):
    async def handler(**kw):
        return await db.search_circulars(kw["query"])
    return handler

def _make_search_kb(db):
    async def handler(**kw):
        return await db.search_knowledge(kw["query"], category=kw.get("category"))
    return handler

def _make_kb_by_category(db):
    async def handler(**kw):
        return await db.get_knowledge_by_category(kw["category"])
    return handler

def _make_get_portfolio(db):
    async def handler(**kw):
        return await db.get_user_portfolio(kw.get("user_id", "user_demo"))
    return handler

def _make_get_profile(db):
    async def handler(**kw):
        return await db.get_user_profile(kw.get("user_id", "user_demo"))
    return handler

def _make_update_profile(db):
    async def handler(**kw):
        uid = kw.pop("user_id", "user_demo")
        return await db.update_user_profile(uid, **kw)
    return handler

def _make_projection():
    async def handler(**kw):
        age = kw.get("current_age", 30)
        ret_age = kw.get("retirement_age", 60)
        monthly = kw.get("monthly_contribution", 5000)
        corpus = kw.get("current_corpus", 0)
        annual_return = kw.get("expected_return_pct", 10) / 100
        increment = kw.get("annual_increment_pct", 5) / 100
        years = ret_age - age
        if years <= 0:
            return {"error": "Retirement age must be greater than current age"}

        monthly_rate = annual_return / 12
        total = corpus
        yearly_breakdown = []
        current_monthly = monthly

        for y in range(1, years + 1):
            for m in range(12):
                total = total * (1 + monthly_rate) + current_monthly
            yearly_breakdown.append({
                "year": y, "age": age + y,
                "monthly_contribution": round(current_monthly),
                "corpus": round(total),
            })
            current_monthly *= (1 + increment)

        lump_sum_60pct = round(total * 0.6)
        annuity_40pct = round(total * 0.4)
        # Rough annuity estimate at 6% annual payout
        monthly_pension = round(annuity_40pct * 0.06 / 12)

        return {
            "projected_corpus": round(total),
            "years_to_retirement": years,
            "lump_sum_60pct": lump_sum_60pct,
            "annuity_40pct": annuity_40pct,
            "estimated_monthly_pension": monthly_pension,
            "assumptions": {
                "annual_return": f"{annual_return*100:.1f}%",
                "annual_contribution_increase": f"{increment*100:.1f}%",
            },
            "yearly_milestones": yearly_breakdown[::5] if len(yearly_breakdown) > 10 else yearly_breakdown,
        }
    return handler

def _make_tax_calc():
    async def handler(**kw):
        basic = kw.get("annual_basic_salary", 0)
        own = kw.get("employee_contribution", 0)
        employer = kw.get("employer_contribution", 0)
        tax_rate = kw.get("tax_bracket_pct", 30) / 100

        # 80CCD(1): up to 10% of basic, within 80C limit of 1.5L
        limit_80ccd1 = min(own, basic * 0.10, 150000)
        # 80CCD(1B): additional 50K exclusive to NPS
        remaining_own = own - limit_80ccd1
        limit_80ccd1b = min(remaining_own, 50000) if remaining_own > 0 else min(own, 50000)
        # 80CCD(2): employer contribution up to 14% (govt) or 10% (private) of basic
        limit_80ccd2 = min(employer, basic * 0.14)

        total_deduction = limit_80ccd1 + limit_80ccd1b + limit_80ccd2
        tax_saved = total_deduction * tax_rate

        return {
            "section_80CCD1": {"deduction": round(limit_80ccd1), "note": "Within 80C limit of Rs 1.5L"},
            "section_80CCD1B": {"deduction": round(limit_80ccd1b), "note": "Additional Rs 50K exclusive for NPS"},
            "section_80CCD2": {"deduction": round(limit_80ccd2), "note": "Employer contribution, no upper cap"},
            "total_deduction": round(total_deduction),
            "estimated_tax_saving": round(tax_saved),
            "effective_return_boost": f"{(tax_saved / max(own + employer, 1)) * 100:.1f}%",
        }
    return handler

def _make_set_alert(db):
    async def handler(**kw):
        uid = kw.get("user_id", "user_demo")
        condition = json.loads(kw.get("condition", "{}")) if isinstance(kw.get("condition"), str) else kw.get("condition", {})
        return await db.create_alert(uid, kw["alert_type"], condition)
    return handler

def _make_list_alerts(db):
    async def handler(**kw):
        return await db.get_user_alerts(kw.get("user_id", "user_demo"))
    return handler
