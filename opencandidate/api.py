"""
FastAPI public API for OpenCandidate.

Public endpoints (per docs/SPEC.md):
  POST /questions                  — submit a citizen question
  GET  /positions                  — list all topics with approved positions
  GET  /positions/{topic}          — latest approved position for a topic
  GET  /audit/{trace_id}           — audit event by event_id or response_id
  GET  /sessions/{session_id}/history  — full conversation history for a session
"""

from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from opencandidate.audit import read_audit_event
from opencandidate.memory import (
    get_positions_for_domain,
    get_session_history,
    init_db,
    list_all_topics,
)
from opencandidate.models import CitizenRequest
from opencandidate.orchestrator import handle_request

app = FastAPI(
    title="OpenCandidate API",
    version="0.1.0",
    description="An AI public policy agent with governed reasoning and full auditability.",
)


@app.on_event("startup")
def startup() -> None:
    init_db()


class QuestionPayload(BaseModel):
    question: str
    session_id: Optional[str] = None
    speaker_name: str = "citizen"


@app.post("/questions")
def ask_question(payload: QuestionPayload):
    request = CitizenRequest(
        question=payload.question,
        session_id=payload.session_id,
        speaker_name=payload.speaker_name,
        channel="api",
    )
    response = handle_request(request)
    return response.model_dump()


@app.get("/positions")
def list_positions():
    topics = list_all_topics()
    return {"topics": topics}


@app.get("/positions/{topic}")
def get_position(topic: str):
    positions = get_positions_for_domain(topic)
    if not positions:
        raise HTTPException(
            status_code=404,
            detail=f"No approved positions found for topic: {topic}",
        )
    return positions[0].model_dump()


@app.get("/audit/{trace_id}")
def get_audit(trace_id: str):
    event = read_audit_event(trace_id)
    if not event:
        raise HTTPException(
            status_code=404,
            detail=f"Audit event not found for trace_id: {trace_id}",
        )
    return event.model_dump()


@app.get("/sessions/{session_id}/history")
def get_session_history_endpoint(session_id: str, limit: int = 20):
    turns = get_session_history(session_id, limit=limit)
    if not turns:
        raise HTTPException(
            status_code=404,
            detail=f"No conversation history found for session: {session_id}",
        )
    return {"session_id": session_id, "turns": [t.model_dump() for t in turns]}
