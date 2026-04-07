from __future__ import annotations
import os
from dataclasses import dataclass, field

@dataclass
class Settings:
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite+aiosqlite:///data/nps.db"))
    debug: bool = field(default_factory=lambda: os.getenv("DEBUG", "false").lower() == "true")
    project_id: str = field(default_factory=lambda: os.getenv("GCP_PROJECT_ID", "hackathonapac"))
    region: str = field(default_factory=lambda: os.getenv("GCP_REGION", "us-central1"))
    disclaimer: str = (
        "Disclaimer: This information is for educational purposes only and does "
        "not constitute financial or investment advice. NPS investments are subject to "
        "market risks. Please consult a PFRDA-registered financial advisor before making "
        "investment decisions. Past performance does not guarantee future returns."
    )
