"""
Candidate Orchestrator — the single control plane entry point.

Owns the full request lifecycle:
  1. Pre-generation governance check
  2. Workflow classification
  3. Policy Reasoner pipeline
  4. Audit event emission
"""

from __future__ import annotations

import os

import anthropic

from opencandidate.audit import emit_audit_event
from opencandidate.constitution import get_constitution_version
from opencandidate.governance import determine_status, pre_generation_check
from opencandidate.memory import get_session_history, init_db, save_turn
from opencandidate.models import (
    AuditEvent,
    CandidateResponse,
    CitizenRequest,
    ConversationTurn,
    CriticResult,
    GovernanceCheck,
    GovernanceVerdict,
    ResponseStatus,
    WorkflowType,
)
from opencandidate.reasoner import run_policy_reasoner

_db_initialized = False


def handle_request(request: CitizenRequest) -> CandidateResponse:
    """
    Main entry point. Classify, govern, reason, audit.
    """
    global _db_initialized
    if not _db_initialized:
        init_db()
        _db_initialized = True

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    # Load session history (if session_id provided) — before governance so critic
    # has full context; after init_db so the table exists
    history: list[ConversationTurn] | None = None
    if request.session_id:
        history = get_session_history(request.session_id, limit=20)

    # Pre-generation governance
    pre_checks = pre_generation_check(request.question)

    if any(c.verdict == GovernanceVerdict.BLOCK for c in pre_checks):
        response = _build_blocked_response(request, pre_checks)
    else:
        response = run_policy_reasoner(request, client, pre_checks, history=history)

    # Workflow classification for audit
    workflow = _classify_workflow(request.question)

    # Emit audit event (always — even for blocked responses)
    audit_event = AuditEvent(
        request_id=request.request_id,
        channel=request.channel,
        workflow_type=workflow,
        model_id="claude-sonnet-4-6",
        constitution_version=get_constitution_version(),
        positions_snapshot=response.positions_referenced,
        governance_checks=response.governance_checks,
        critic_passed=response.critic_result.overall_pass,
        final_response_hash=response.response_hash,
        response_id=response.response_id,
    )
    emit_audit_event(audit_event)

    # Persist conversation turns after audit so memory failure never corrupts the audit trail
    if request.session_id:
        save_turn(request.session_id, request.speaker_name, request.question)
        save_turn(request.session_id, "agent", response.final_answer)

    return response


def _classify_workflow(question: str) -> WorkflowType:
    """Keyword-based workflow routing for MVP."""
    q = question.lower()
    if any(kw in q for kw in ["propose", "draft a policy", "create a policy", "write a policy"]):
        return WorkflowType.POLICY_GENERATION
    if any(kw in q for kw in ["debate", "argue against", "counter-argument", "steelman"]):
        return WorkflowType.DEBATE
    return WorkflowType.QUESTION_ANSWER


def _build_blocked_response(
    request: CitizenRequest,
    pre_checks: list[GovernanceCheck],
) -> CandidateResponse:
    """Build a safe response for blocked requests without calling the LLM."""
    import hashlib

    final_answer = (
        "This request cannot be processed. It matches a governance policy restriction. "
        "If you believe this is an error, please contact the OpenCandidate oversight team."
    )
    return CandidateResponse(
        request_id=request.request_id,
        final_answer=final_answer,
        rationale="Blocked by pre-generation governance check.",
        sources=[],
        positions_referenced=[],
        confidence="uncertain",
        status=ResponseStatus.ESCALATED,
        governance_checks=pre_checks,
        critic_result=CriticResult(overall_pass=False),
        response_hash=hashlib.sha256(final_answer.encode()).hexdigest(),
    )
