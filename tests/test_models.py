"""Tests for core data models."""

import hashlib
import json
import uuid
from datetime import datetime

import pytest

from opencandidate.models import (
    AuditEvent,
    CandidateResponse,
    CitizenRequest,
    CriticResult,
    GovernanceCheck,
    GovernanceVerdict,
    PolicyPosition,
    ResponseStatus,
    WorkflowType,
)


def test_citizen_request_auto_uuid():
    r = CitizenRequest(question="What is your housing policy?")
    assert r.request_id
    uuid.UUID(r.request_id)  # Raises if not valid UUID


def test_citizen_request_defaults():
    r = CitizenRequest(question="test")
    assert r.channel == "cli"
    assert r.session_id is None
    assert isinstance(r.timestamp, datetime)


def test_candidate_response_hash_computed():
    response = CandidateResponse(
        request_id="req-1",
        final_answer="We support affordable housing reform.",
        rationale="Grounded in equity.",
        status=ResponseStatus.STABLE,
        critic_result=CriticResult(overall_pass=True),
    )
    expected_hash = hashlib.sha256("We support affordable housing reform.".encode()).hexdigest()
    assert response.response_hash == expected_hash


def test_candidate_response_hash_is_sha256_hex():
    response = CandidateResponse(
        request_id="req-2",
        final_answer="Climate action is urgent.",
        rationale="Based on evidence.",
        status=ResponseStatus.STABLE,
        critic_result=CriticResult(overall_pass=True),
    )
    assert len(response.response_hash) == 64
    int(response.response_hash, 16)  # Raises if not valid hex


def test_audit_event_serializes_to_json():
    event = AuditEvent(
        request_id="req-3",
        channel="cli",
        workflow_type=WorkflowType.QUESTION_ANSWER,
        model_id="claude-sonnet-4-6",
        constitution_version="1.0.0",
        critic_passed=True,
        final_response_hash="abc123",
        response_id="res-1",
    )
    raw = event.model_dump_json()
    parsed = json.loads(raw)
    assert parsed["request_id"] == "req-3"
    assert parsed["model_id"] == "claude-sonnet-4-6"
    assert parsed["critic_passed"] is True


def test_audit_event_auto_uuid():
    event = AuditEvent(
        request_id="req-4",
        channel="api",
        workflow_type=WorkflowType.QUESTION_ANSWER,
        model_id="claude-sonnet-4-6",
        constitution_version="1.0.0",
        critic_passed=False,
        final_response_hash="def456",
        response_id="res-2",
    )
    uuid.UUID(event.event_id)


def test_critic_result_defaults():
    cr = CriticResult()
    assert cr.contradictions == []
    assert cr.unsupported_claims == []
    assert cr.bias_flags == []
    assert cr.overall_pass is True


def test_policy_position_roundtrip():
    now = datetime.utcnow()
    pos = PolicyPosition(
        position_id="pos_housing_v1",
        topic="housing",
        version=1,
        summary="Expand affordable housing.",
        detail="Full detail text.",
        supporting_values=["equity", "harm_prevention"],
        created_at=now,
        updated_at=now,
        approved=True,
    )
    data = pos.model_dump()
    assert data["position_id"] == "pos_housing_v1"
    assert data["version"] == 1
    assert "equity" in data["supporting_values"]
