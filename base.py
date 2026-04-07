"""Base agent class for NPS assistant."""

from __future__ import annotations
import logging
import time
from typing import Any, Optional
from models.database import DatabaseManager
from utils.gemini_client import GeminiClient
from mcp.tools import MCPToolRegistry

logger = logging.getLogger("nps.agents")

class BaseAgent:
    name: str = "base"
    system_prompt: str = "You are a helpful NPS pension assistant."

    def __init__(self, db: DatabaseManager, llm: GeminiClient, tool_registry: MCPToolRegistry):
        self.db = db
        self.llm = llm
        self.tools = tool_registry

    async def process(self, message: str, entities: dict = None, session_id: str = "") -> dict:
        raise NotImplementedError

    async def _call_llm(self, prompt: str, **kwargs) -> dict:
        return await self.llm.generate(prompt, system_instruction=self.system_prompt, **kwargs)

    async def _log(self, session_id: str, action: str,
                    input_data: str = "", output_data: str = "", duration_ms: int = 0):
        await self.db.log_agent_action(session_id, self.name, action, input_data, output_data[:2000], duration_ms)
