"""
NPS Financial Assistant — Main Application
============================================
Multi-agent AI system for NPS scheme guidance, performance tracking,
and regulatory updates. Powered by Google Gemini 2.5 on Google Cloud.
"""

from __future__ import annotations

import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config.settings import Settings
from models.database import DatabaseManager
from agents.orchestrator import OrchestratorAgent
from routes import nps_routes

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
logger = logging.getLogger("nps")

settings = Settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initialising NPS database …")
    db = DatabaseManager(settings.database_url)
    await db.initialise()
    app.state.db = db

    logger.info("Initialising NPS orchestrator …")
    orchestrator = OrchestratorAgent(db=db, settings=settings)
    await orchestrator.initialise()
    app.state.orchestrator = orchestrator

    logger.info("NPS Financial Assistant ready ✓")
    yield
    await db.close()


app = FastAPI(
    title="NPS Financial Assistant",
    description="Multi-agent AI system for National Pension System guidance, powered by Gemini 2.5",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

app.mount("/static", StaticFiles(directory="static"), name="static")
app.include_router(nps_routes.router, prefix="/api", tags=["NPS"])


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    with open("templates/dashboard.html") as fh:
        return HTMLResponse(content=fh.read())


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "NPS Financial Assistant",
        "timestamp": datetime.utcnow().isoformat(),
        "agents": ["orchestrator", "portfolio", "regulation", "knowledge", "advisory_workflow"],
    }


@app.post("/api/chat")
async def chat(request: Request):
    body = await request.json()
    user_message = body.get("message", "")
    session_id = body.get("session_id", str(uuid.uuid4()))

    if not user_message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    orchestrator: OrchestratorAgent = request.app.state.orchestrator
    result = await orchestrator.process(user_message, session_id=session_id)

    return JSONResponse(content={
        "session_id": session_id,
        "response": result["response"],
        "agents_used": result.get("agents_used", []),
        "actions_taken": result.get("actions_taken", []),
        "intent": result.get("intent", ""),
        "timestamp": datetime.utcnow().isoformat(),
    })


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("PORT", 8080)), reload=settings.debug)
