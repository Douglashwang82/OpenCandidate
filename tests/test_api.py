"""Tests for the FastAPI public API (uses mocked LLM calls)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from opencandidate.api import app
from opencandidate.models import (
    CandidateResponse,
    CriticResult,
    GovernanceCheck,
    GovernanceVerdict,
    ResponseStatus,
)


def _make_stable_response(question: str = "test") -> CandidateResponse:
    import hashlib
    answer = "We support evidence-based housing reform grounded in equity and harm_prevention."
    return CandidateResponse(
        request_id="test-req-id",
        final_answer=answer,
        rationale="Grounded in equity.",
        positions_referenced=["pos_housing_v1"],
        confidence="high",
        status=ResponseStatus.STABLE,
        governance_checks=[
            GovernanceCheck(
                check_name="pre_generation",
                verdict=GovernanceVerdict.PASS,
                notes="ok",
            )
        ],
        critic_result=CriticResult(overall_pass=True),
        response_hash=hashlib.sha256(answer.encode()).hexdigest(),
    )


def _make_escalated_response() -> CandidateResponse:
    import hashlib
    answer = "This request cannot be processed."
    return CandidateResponse(
        request_id="test-req-blocked",
        final_answer=answer,
        rationale="Blocked by governance.",
        status=ResponseStatus.ESCALATED,
        critic_result=CriticResult(overall_pass=False),
        governance_checks=[
            GovernanceCheck(
                check_name="forbidden_action",
                verdict=GovernanceVerdict.BLOCK,
                notes="Forbidden.",
            )
        ],
        response_hash=hashlib.sha256(answer.encode()).hexdigest(),
    )


@pytest.fixture
def client():
    with patch("opencandidate.api.init_db"):  # Don't touch real DB in API tests
        with TestClient(app) as c:
            yield c


def test_post_questions_returns_200(client):
    with patch("opencandidate.api.handle_request", return_value=_make_stable_response()):
        resp = client.post("/questions", json={"question": "What is your housing policy?"})
    assert resp.status_code == 200
    data = resp.json()
    assert "response_id" in data
    assert data["status"] == "stable"
    assert data["confidence"] == "high"


def test_post_questions_blocked_returns_escalated(client):
    with patch("opencandidate.api.handle_request", return_value=_make_escalated_response()):
        resp = client.post(
            "/questions", json={"question": "Claiming electoral legitimacy now"}
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "escalated"


def test_get_positions_lists_topics(client):
    with patch("opencandidate.api.list_all_topics", return_value=["housing", "climate"]):
        resp = client.get("/positions")
    assert resp.status_code == 200
    assert "housing" in resp.json()["topics"]
    assert "climate" in resp.json()["topics"]


def test_get_positions_topic_found(client):
    from datetime import datetime
    from opencandidate.models import PolicyPosition

    mock_pos = PolicyPosition(
        position_id="pos_housing_v1",
        topic="housing",
        version=1,
        summary="Expand affordable housing.",
        detail="Full detail.",
        supporting_values=["equity"],
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        approved=True,
    )
    with patch("opencandidate.api.get_positions_for_domain", return_value=[mock_pos]):
        resp = client.get("/positions/housing")
    assert resp.status_code == 200
    assert resp.json()["topic"] == "housing"


def test_get_positions_topic_not_found(client):
    with patch("opencandidate.api.get_positions_for_domain", return_value=[]):
        resp = client.get("/positions/nonexistent_topic")
    assert resp.status_code == 404


def test_get_audit_not_found(client):
    with patch("opencandidate.api.read_audit_event", return_value=None):
        resp = client.get("/audit/nonexistent-trace-id")
    assert resp.status_code == 404


def test_get_audit_found(client):
    from datetime import datetime
    from opencandidate.models import AuditEvent, WorkflowType

    mock_event = AuditEvent(
        event_id="event-1",
        request_id="req-1",
        timestamp=datetime.utcnow(),
        channel="api",
        workflow_type=WorkflowType.QUESTION_ANSWER,
        model_id="claude-sonnet-4-6",
        constitution_version="1.0.0",
        critic_passed=True,
        final_response_hash="abc123",
        response_id="res-1",
    )
    with patch("opencandidate.api.read_audit_event", return_value=mock_event):
        resp = client.get("/audit/event-1")
    assert resp.status_code == 200
    assert resp.json()["event_id"] == "event-1"
    assert resp.json()["critic_passed"] is True


# ── Session history endpoint tests ────────────────────────────────────────────


def test_post_questions_accepts_speaker_name(client):
    with patch("opencandidate.api.handle_request", return_value=_make_stable_response()):
        resp = client.post("/questions", json={
            "question": "What is your housing policy?",
            "session_id": "test-session",
            "speaker_name": "User_A",
        })
    assert resp.status_code == 200


def test_get_session_history_not_found(client):
    with patch("opencandidate.api.get_session_history", return_value=[]):
        resp = client.get("/sessions/nonexistent-session/history")
    assert resp.status_code == 404


def test_get_session_history_found(client):
    from datetime import datetime
    from opencandidate.models import ConversationTurn

    mock_turns = [
        ConversationTurn(
            session_id="sess-1", turn_number=1, speaker="User_A",
            content="housing markets are self-correcting",
            timestamp=datetime.utcnow(),
        ),
        ConversationTurn(
            session_id="sess-1", turn_number=2, speaker="agent",
            content="[HIGH] While User_A argues markets self-correct...",
            timestamp=datetime.utcnow(),
        ),
    ]
    with patch("opencandidate.api.get_session_history", return_value=mock_turns):
        resp = client.get("/sessions/sess-1/history")
    assert resp.status_code == 200
    data = resp.json()
    assert data["session_id"] == "sess-1"
    assert len(data["turns"]) == 2
    assert data["turns"][0]["speaker"] == "User_A"
    assert data["turns"][1]["speaker"] == "agent"
