"""
Google Gemini 2.5 client — NPS Financial Assistant version.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

logger = logging.getLogger("nps.llm")

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"

NPS_INTENTS = (
    "check_nav, compare_funds, fund_performance, "
    "get_circulars, search_circulars, circular_impact, "
    "explain_rules, tax_benefits, withdrawal_rules, annuity_info, "
    "scheme_explanation, choosing_pfm, "
    "portfolio_review, rebalance_suggestion, retirement_projection, "
    "update_profile, check_profile, "
    "set_alert, list_alerts, "
    "nps_vatsalya, atal_pension, "
    "general_query, greeting, help"
)


class GeminiClient:
    def __init__(self, api_key: str = "", model: str = "gemini-2.5-flash"):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.model = model
        self._client = httpx.AsyncClient(timeout=60.0)

    async def generate(self, prompt: str, system_instruction: str = "",
                       tools: list[dict] | None = None, temperature: float = 0.3,
                       max_tokens: int = 4096) -> dict:
        url = f"{GEMINI_ENDPOINT}/{self.model}:generateContent?key={self.api_key}"
        body: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_instruction:
            body["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if tools:
            body["tools"] = [{"functionDeclarations": tools}]

        try:
            resp = await self._client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            logger.error("Gemini HTTP error: %s — %s", exc.response.status_code, exc.response.text)
            return {"text": f"LLM error: {exc.response.status_code}", "function_calls": [], "raw": {}}
        except Exception as exc:
            logger.error("Gemini request failed: %s", exc)
            return {"text": f"LLM error: {exc}", "function_calls": [], "raw": {}}

        return self._parse_response(data)

    async def classify_intent(self, message: str) -> dict:
        system = (
            "You are an intent classifier for an NPS (National Pension System) financial assistant. "
            f"Classify the user message into exactly ONE intent from: {NPS_INTENTS}. "
            "Extract entities: pfm_name, scheme_type (E/C/G/A), tier (I/II), date, amount, "
            "age, risk_profile, query, category. "
            "Respond ONLY with JSON: {\"intent\": \"...\", \"entities\": {...}, \"confidence\": 0.0-1.0}"
        )
        result = await self.generate(message, system_instruction=system, temperature=0.1)
        text = result.get("text", "").strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            logger.warning("Intent parse failed: %s", text[:200])
            return {"intent": "general_query", "entities": {}, "confidence": 0.5}

    async def summarise(self, content: str, instruction: str = "Summarise concisely.") -> str:
        result = await self.generate(content, system_instruction=instruction, temperature=0.2)
        return result.get("text", "")

    @staticmethod
    def _parse_response(data: dict) -> dict:
        text_parts, function_calls = [], []
        for candidate in data.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                if "text" in part:
                    text_parts.append(part["text"])
                if "functionCall" in part:
                    fc = part["functionCall"]
                    function_calls.append({"name": fc.get("name", ""), "args": fc.get("args", {})})
        return {"text": "\n".join(text_parts).strip(), "function_calls": function_calls, "raw": data}

    async def close(self):
        await self._client.aclose()
