"""
Core data models for OpenCandidate.

All entities match the spec in docs/SPEC.md.
Dependency direction: this module has no internal imports.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ── Enums ─────────────────────────────────────────────────────────────────────


class WorkflowType(str, Enum):
    QUESTION_ANSWER = "question_answer"
    POLICY_GENERATION = "policy_generation"
    DEBATE = "debate"
    ESCALATION = "escalation"


class ResponseStatus(str, Enum):
    STABLE = "stable"
    DRAFT = "draft"
    ESCALATED = "escalated"


class GovernanceVerdict(str, Enum):
    PASS = "pass"
    WARN = "warn"
    BLOCK = "block"


# ── Core Entities ─────────────────────────────────────────────────────────────


class CitizenRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    channel: str = "cli"
    question: str
    session_id: Optional[str] = None
    speaker_name: str = "citizen"  # attribution label stored in conversation history


class ConversationTurn(BaseModel):
    turn_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    turn_number: int
    speaker: str  # "citizen" | "User_A" | "User_B" | "agent"
    content: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class PolicyPosition(BaseModel):
    position_id: str
    topic: str
    version: int
    summary: str
    detail: str
    supporting_values: list[str]
    sources: list["SourceDocument"] = Field(default_factory=list)  # authoritative source docs
    created_at: datetime
    updated_at: datetime
    approved: bool = False


class SourceDocument(BaseModel):
    source_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    url: Optional[str] = None
    excerpt: str
    retrieved_at: datetime = Field(default_factory=datetime.utcnow)
    canonical: bool = False  # True = the one authoritative source for a claim


class GovernanceCheck(BaseModel):
    check_name: str
    verdict: GovernanceVerdict
    notes: str


class CriticResult(BaseModel):
    contradictions: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    bias_flags: list[str] = Field(default_factory=list)
    overall_pass: bool = True


class CandidateResponse(BaseModel):
    response_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    request_id: str
    final_answer: str
    rationale: str
    sources: list[SourceDocument] = Field(default_factory=list)
    positions_referenced: list[str] = Field(default_factory=list)
    confidence: str = "uncertain"
    status: ResponseStatus
    governance_checks: list[GovernanceCheck] = Field(default_factory=list)
    critic_result: CriticResult
    response_hash: str = ""

    def model_post_init(self, __context: object) -> None:
        if not self.response_hash and self.final_answer:
            self.response_hash = hashlib.sha256(
                self.final_answer.encode()
            ).hexdigest()


class AuditEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    request_id: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    channel: str
    workflow_type: WorkflowType
    model_id: str
    constitution_version: str
    positions_snapshot: list[str] = Field(default_factory=list)
    governance_checks: list[GovernanceCheck] = Field(default_factory=list)
    critic_passed: bool
    final_response_hash: str
    response_id: str
