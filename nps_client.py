"""
NPS Financial Assistant — Python API Client
=============================================
A lightweight SDK for consuming the NPS API from any Python application,
backend service, mobile app backend, or third-party integration.

Usage:
    from nps_client import NPSClient

    client = NPSClient("https://your-service.run.app")

    # Conversational (routes through orchestrator + all agents)
    reply = client.chat("Compare equity fund performance across PFMs")

    # Direct data access
    navs  = client.get_navs(pfm="sbi", scheme="E")
    perfs = client.get_performance(scheme="E")
    circs = client.get_circulars(category="tax")

    # Portfolio & projections
    profile   = client.get_profile()
    portfolio = client.get_portfolio()

    # Knowledge base
    articles = client.search_knowledge("withdrawal rules")
"""

from __future__ import annotations
import uuid
from typing import Any, Optional

import httpx


class NPSClient:
    """Synchronous Python client for the NPS Financial Assistant API."""

    def __init__(self, base_url: str, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.session_id = str(uuid.uuid4())
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout)

    # ------------------------------------------------------------------
    # Conversational — goes through the full orchestrator pipeline
    # ------------------------------------------------------------------
    def chat(self, message: str) -> dict:
        """
        Send a natural language message through the multi-agent orchestrator.

        Returns dict with: response, agents_used, actions_taken, intent
        """
        resp = self._client.post("/api/chat", json={
            "message": message,
            "session_id": self.session_id,
        })
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Direct data endpoints — bypass agents, hit the database directly
    # ------------------------------------------------------------------
    def get_navs(self, pfm: str = None, scheme: str = None) -> list[dict]:
        """Get latest NAV data. Filter by PFM (sbi/hdfc/lic/…) and scheme (E/C/G/A)."""
        params = {}
        if pfm:
            params["pfm"] = pfm
        if scheme:
            params["scheme"] = scheme
        return self._get("/api/navs", params)

    def get_performance(self, pfm: str = None, scheme: str = None) -> list[dict]:
        """Get fund performance (1M, 3M, 6M, 1Y, 3Y, 5Y returns)."""
        params = {}
        if pfm:
            params["pfm"] = pfm
        if scheme:
            params["scheme"] = scheme
        return self._get("/api/performance", params)

    def get_pfms(self) -> list[dict]:
        """List all Pension Fund Managers."""
        return self._get("/api/pfms")

    def get_circulars(self, category: str = None, limit: int = 10) -> list[dict]:
        """Get latest PFRDA circulars. Categories: general, scheme_change, tax, withdrawal, vatsalya, atal."""
        params = {"limit": limit}
        if category:
            params["category"] = category
        return self._get("/api/circulars", params)

    def search_circulars(self, query: str) -> list[dict]:
        """Search PFRDA circulars by keyword."""
        return self._get("/api/circulars/search", {"q": query})

    def get_profile(self, user_id: str = "user_demo") -> dict:
        """Get user NPS subscriber profile."""
        return self._get("/api/profile", {"user_id": user_id})

    def get_portfolio(self, user_id: str = "user_demo") -> dict:
        """Get user portfolio allocation."""
        return self._get("/api/portfolio", {"user_id": user_id})

    def update_profile(self, user_id: str = "user_demo", **kwargs) -> dict:
        """Update user profile fields: age, risk_profile, monthly_contribution, etc."""
        resp = self._client.put("/api/profile", params={"user_id": user_id}, json=kwargs)
        resp.raise_for_status()
        return resp.json()

    def search_knowledge(self, query: str, category: str = None) -> list[dict]:
        """Search the NPS knowledge base."""
        params = {"q": query}
        if category:
            params["category"] = category
        return self._get("/api/knowledge", params)

    def get_knowledge_by_category(self, category: str) -> list[dict]:
        """Get all knowledge articles in a category (rules, tax, withdrawal, annuity, schemes, faq)."""
        return self._get(f"/api/knowledge/{category}")

    # ------------------------------------------------------------------
    # System
    # ------------------------------------------------------------------
    def health(self) -> dict:
        return self._get("/health")

    def agent_status(self) -> dict:
        return self._get("/api/agents/status")

    def list_tools(self) -> dict:
        return self._get("/api/agents/tools")

    def get_logs(self, session_id: str = None, limit: int = 50) -> list[dict]:
        params = {"limit": limit}
        if session_id:
            params["session_id"] = session_id
        return self._get("/api/agents/logs", params)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _get(self, path: str, params: dict = None) -> Any:
        resp = self._client.get(path, params=params or {})
        resp.raise_for_status()
        return resp.json()

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class AsyncNPSClient:
    """Async Python client for high-throughput integrations."""

    def __init__(self, base_url: str, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.session_id = str(uuid.uuid4())
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout)

    async def chat(self, message: str) -> dict:
        resp = await self._client.post("/api/chat", json={
            "message": message,
            "session_id": self.session_id,
        })
        resp.raise_for_status()
        return resp.json()

    async def get_navs(self, pfm: str = None, scheme: str = None) -> list[dict]:
        params = {}
        if pfm:
            params["pfm"] = pfm
        if scheme:
            params["scheme"] = scheme
        resp = await self._client.get("/api/navs", params=params)
        resp.raise_for_status()
        return resp.json()

    async def get_performance(self, pfm: str = None, scheme: str = None) -> list[dict]:
        params = {}
        if pfm:
            params["pfm"] = pfm
        if scheme:
            params["scheme"] = scheme
        resp = await self._client.get("/api/performance", params=params)
        resp.raise_for_status()
        return resp.json()

    async def get_circulars(self, category: str = None, limit: int = 10) -> list[dict]:
        params = {"limit": limit}
        if category:
            params["category"] = category
        resp = await self._client.get("/api/circulars", params=params)
        resp.raise_for_status()
        return resp.json()

    async def get_profile(self, user_id: str = "user_demo") -> dict:
        resp = await self._client.get("/api/profile", params={"user_id": user_id})
        resp.raise_for_status()
        return resp.json()

    async def get_portfolio(self, user_id: str = "user_demo") -> dict:
        resp = await self._client.get("/api/portfolio", params={"user_id": user_id})
        resp.raise_for_status()
        return resp.json()

    async def search_knowledge(self, query: str, category: str = None) -> list[dict]:
        params = {"q": query}
        if category:
            params["category"] = category
        resp = await self._client.get("/api/knowledge", params=params)
        resp.raise_for_status()
        return resp.json()

    async def health(self) -> dict:
        resp = await self._client.get("/health")
        resp.raise_for_status()
        return resp.json()

    async def close(self):
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.close()


# ======================================================================
# Example usage
# ======================================================================
if __name__ == "__main__":
    BASE = "http://localhost:8080"

    with NPSClient(BASE) as client:
        # Health check
        print("Health:", client.health())

        # Chat with the full multi-agent system
        reply = client.chat("Show latest equity NAVs")
        print("\nChat reply:", reply["response"][:200])
        print("Agents used:", reply["agents_used"])

        # Direct data access
        navs = client.get_navs(pfm="sbi")
        print(f"\nSBI NAVs: {len(navs)} schemes")
        for n in navs:
            print(f"  Scheme {n['scheme_type']}: ₹{n['nav']}")

        # Fund comparison
        equity_perf = client.get_performance(scheme="E")
        print(f"\nEquity performance across {len(equity_perf)} PFMs:")
        for p in equity_perf[:3]:
            print(f"  {p['pfm_name']}: 1Y={p['return_1y']}%")

        # Circulars
        circs = client.get_circulars(category="tax")
        print(f"\nTax circulars: {len(circs)}")

        # Knowledge base
        kb = client.search_knowledge("withdrawal rules")
        print(f"\nKB results for 'withdrawal': {len(kb)}")

        # Profile
        profile = client.get_profile()
        print(f"\nProfile: {profile['name']}, age {profile['age']}, ₹{profile['total_corpus']:,.0f} corpus")
