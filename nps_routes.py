"""NPS API routes — fund data, circulars, portfolio, knowledge."""

from __future__ import annotations
from fastapi import APIRouter, Request
from pydantic import BaseModel
from typing import Optional

router = APIRouter()


# --- NAV & Performance ---
@router.get("/navs")
async def latest_navs(request: Request, pfm: str = None, scheme: str = None):
    db = request.app.state.db
    pfm_id = None
    if pfm:
        pfm_map = {"sbi": "pfm_sbi", "lic": "pfm_lic", "hdfc": "pfm_hdfc",
                    "icici": "pfm_icici", "kotak": "pfm_kotak", "uti": "pfm_uti"}
        pfm_id = pfm_map.get(pfm.lower(), pfm)
    return await db.get_latest_navs(pfm_id=pfm_id, scheme_type=scheme)


@router.get("/performance")
async def fund_performance(request: Request, pfm: str = None, scheme: str = None):
    db = request.app.state.db
    pfm_map = {"sbi": "pfm_sbi", "lic": "pfm_lic", "hdfc": "pfm_hdfc",
                "icici": "pfm_icici", "kotak": "pfm_kotak", "uti": "pfm_uti"}
    pfm_id = pfm_map.get(pfm.lower(), pfm) if pfm else None
    return await db.get_fund_performance(pfm_id=pfm_id, scheme_type=scheme)


@router.get("/pfms")
async def list_pfms(request: Request):
    db = request.app.state.db
    return await db.list_pfms()


# --- Circulars ---
@router.get("/circulars")
async def get_circulars(request: Request, category: str = None, limit: int = 10):
    db = request.app.state.db
    return await db.get_latest_circulars(category=category, limit=limit)


@router.get("/circulars/search")
async def search_circulars(request: Request, q: str = ""):
    db = request.app.state.db
    return await db.search_circulars(q)


# --- Portfolio ---
@router.get("/profile")
async def get_profile(request: Request, user_id: str = "user_demo"):
    db = request.app.state.db
    return await db.get_user_profile(user_id)


@router.get("/portfolio")
async def get_portfolio(request: Request, user_id: str = "user_demo"):
    db = request.app.state.db
    return await db.get_user_portfolio(user_id)


class ProfileUpdate(BaseModel):
    age: Optional[int] = None
    risk_profile: Optional[str] = None
    monthly_contribution: Optional[float] = None
    current_pfm: Optional[str] = None
    investment_choice: Optional[str] = None


@router.put("/profile")
async def update_profile(body: ProfileUpdate, request: Request, user_id: str = "user_demo"):
    db = request.app.state.db
    return await db.update_user_profile(user_id, **body.model_dump(exclude_none=True))


# --- Knowledge ---
@router.get("/knowledge")
async def search_knowledge(request: Request, q: str = "", category: str = None):
    db = request.app.state.db
    return await db.search_knowledge(q, category=category)


@router.get("/knowledge/{category}")
async def knowledge_by_category(category: str, request: Request):
    db = request.app.state.db
    return await db.get_knowledge_by_category(category)


# --- Agents ---
@router.get("/agents/status")
async def agent_status(request: Request):
    orchestrator = request.app.state.orchestrator
    return {
        "orchestrator": "active",
        "sub_agents": {name: {"name": agent.name, "status": "active"}
                       for name, agent in orchestrator.sub_agents.items()},
        "mcp_tools": orchestrator.tool_registry.tool_names,
        "tool_count": len(orchestrator.tool_registry.tool_names),
    }


@router.get("/agents/tools")
async def list_tools(request: Request):
    orchestrator = request.app.state.orchestrator
    return {"tools": [{"name": t.name, "description": t.description, "category": t.category}
                      for t in orchestrator.tool_registry.list_tools()]}


@router.get("/agents/logs")
async def get_logs(request: Request, session_id: str = None, limit: int = 50):
    db = request.app.state.db
    return await db.get_agent_logs(session_id=session_id, limit=limit)
