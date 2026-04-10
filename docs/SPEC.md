# OpenCandidate — Implementation Specification

**Version:** 0.1.0  
**Date:** 2026-04-10  
**Status:** Active

---

## Overview

OpenCandidate is a governed AI agent that answers citizen policy questions with consistency, transparent values, and a full audit trail. This document specifies the MVP implementation: a Python system with a CLI and FastAPI server, backed by a SQLite position store, an explicit YAML value constitution, and an append-only JSONL audit log.

---

## System Components

### 1. Value Constitution (`constitution/values.yaml`)

The canonical reference for all policy reasoning. Not injected as a hidden prompt — referenced explicitly in each reasoning stage and stored as a version-controlled YAML file.

Fields per value: `key`, `label`, `statement`, `priority` (1 = highest).

Also contains: `governance_rules` (must-never lists) and `forbidden_actions` (pre-generation blocklist).

### 2. Policy Position Store (`positions/positions.db`)

SQLite database. Schema:

```sql
CREATE TABLE policy_positions (
    position_id   TEXT PRIMARY KEY,
    topic         TEXT NOT NULL,
    version       INTEGER NOT NULL,
    summary       TEXT NOT NULL,
    detail        TEXT NOT NULL,
    supporting_values TEXT NOT NULL,  -- JSON array of value keys
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    approved      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_topic    ON policy_positions(topic);
CREATE INDEX idx_approved ON policy_positions(approved);
```

**Invariants:**
- Old versions are never deleted — only superseded by higher version numbers.
- `get_positions_for_domain()` returns only `approved = 1` rows at the latest version.
- Seed positions are loaded from `positions/seed/*.yaml` on first `init_db()` call.

### 3. Governance Layer (`opencandidate/governance.py`)

Runs in two phases:

**Pre-generation** (before any Claude API call):
- `forbidden_action_check` — keyword/pattern scan against `values.yaml` forbidden_actions list → BLOCK
- `prompt_injection_check` — heuristic scan for injection patterns → WARN

**Post-generation** (after draft, before finalization):
- `safety_check` — content pattern scan → PASS/WARN/BLOCK
- `value_alignment_check` — ensures draft references at least one constitution value → PASS/WARN
- `critic_integration_check` — converts CriticResult into GovernanceCheck

**Decision rule:**
- Any BLOCK → `ResponseStatus.ESCALATED`, no LLM content returned to user
- Any WARN → `ResponseStatus.DRAFT`
- All PASS → `ResponseStatus.STABLE`

### 4. Policy Reasoner Pipeline (`opencandidate/reasoner.py`)

4-stage pipeline with distinct Claude API calls:

| Stage | Function | Claude Call | Output |
|---|---|---|---|
| 1 | `parse_intent` | Yes | `{domain, intent_type, sub_topics}` |
| 2 | `retrieve_context` | No | `list[PolicyPosition]` |
| 3 | `generate_draft` | Yes (Speaker agent) | `(draft_answer, rationale)` |
| 4 | `critic_pass` | Yes (Critic agent) | `CriticResult` |

Finalization:
- `critic_result.overall_pass == False` → ESCALATED
- Critic flagged minor issues → revision call → DRAFT
- Clean → STABLE, SHA-256 hash written to `CandidateResponse.response_hash`

Model: `claude-sonnet-4-6` for all calls.

### 5. Candidate Orchestrator (`opencandidate/orchestrator.py`)

Single public entry point. Owns the full request lifecycle:
1. Pre-generation governance check
2. Workflow classification (keyword routing for MVP)
3. Policy Reasoner pipeline
4. Audit event emission

### 6. Audit Log (`audit_logs/audit_YYYYMMDD.jsonl`)

Append-only JSONL. One file per calendar day. One line per response. Never modified after write.

---

## Data Model

### `CitizenRequest`
| Field | Type | Notes |
|---|---|---|
| request_id | str (UUID4) | Auto-generated |
| timestamp | datetime | UTC |
| channel | str | `cli` \| `api` \| `web` |
| question | str | Raw citizen input |
| session_id | str? | Optional session grouping |

### `PolicyPosition`
| Field | Type | Notes |
|---|---|---|
| position_id | str | `pos_{topic}_v{version}` |
| topic | str | Domain key (e.g. `housing`) |
| version | int | Monotonically increasing |
| summary | str | One-sentence public stance |
| detail | str | Full position text |
| supporting_values | list[str] | Value keys from constitution |
| approved | bool | Only approved shown publicly |

### `GovernanceCheck`
| Field | Type | Notes |
|---|---|---|
| check_name | str | `safety`, `value_alignment`, etc. |
| verdict | enum | `pass` \| `warn` \| `block` |
| notes | str | Human-readable explanation |

### `CriticResult`
| Field | Type | Notes |
|---|---|---|
| contradictions | list[str] | Each contradiction described |
| unsupported_claims | list[str] | Claims needing evidence |
| bias_flags | list[str] | Framing concerns |
| overall_pass | bool | False triggers ESCALATED |

### `CandidateResponse`
| Field | Type | Notes |
|---|---|---|
| response_id | str (UUID4) | Trace ID shown to user |
| request_id | str | Links to CitizenRequest |
| final_answer | str | Public-facing answer |
| rationale | str | One-sentence value citation |
| sources | list[SourceDocument] | Referenced sources |
| positions_referenced | list[str] | position_ids used |
| confidence | str | `high` \| `medium` \| `low` \| `uncertain` |
| status | enum | `stable` \| `draft` \| `escalated` |
| governance_checks | list[GovernanceCheck] | All checks, all verdicts |
| critic_result | CriticResult | Full critic output |
| response_hash | str | SHA-256 of `final_answer` |

### `AuditEvent`
| Field | Type | Notes |
|---|---|---|
| event_id | str (UUID4) | Audit record identifier |
| request_id | str | Links to CitizenRequest |
| timestamp | datetime | UTC, at emission time |
| channel | str | Source channel |
| workflow_type | enum | `question_answer` \| `policy_generation` \| `debate` \| `escalation` |
| model_id | str | `claude-sonnet-4-6` |
| constitution_version | str | e.g. `1.0.0` |
| positions_snapshot | list[str] | position_ids at time of request |
| governance_checks | list[GovernanceCheck] | All verdicts |
| critic_passed | bool | |
| final_response_hash | str | SHA-256 of response |
| response_id | str | Links to CandidateResponse |

---

## API Surface

### Public Endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/questions` | Submit a citizen question |
| GET | `/responses/{id}` | Retrieve a response by response_id |
| GET | `/positions` | List all topics with approved positions |
| GET | `/positions/{topic}` | Get latest approved position for topic |
| GET | `/audit/{traceId}` | Get audit event by event_id or response_id |

### Request/Response Shapes

**POST /questions**
```json
{
  "question": "What is your position on affordable housing?",
  "session_id": "optional-session-uuid"
}
```
Returns: `CandidateResponse` (full JSON)

---

## Confidence Labels

All Speaker agent responses must include exactly one of:
- `[HIGH]` — strong evidence from approved positions and cited sources
- `[MEDIUM]` — position exists but evidence is partial
- `[LOW]` — adjacent domain, extrapolating from known positions
- `[UNCERTAIN]` — no position exists, acknowledging knowledge gap

---

## Security Constraints

- Prompt injection heuristics applied pre-generation
- Immutable audit log — append-only at file level
- SHA-256 hash of every final answer included in audit event
- Forbidden action blocklist evaluated before any Claude API call is made

---

## MVP Scope (v0.1.0)

In scope:
- CLI and FastAPI entry points
- Single orchestrator service
- Speaker agent (primary) + Critic agent (adversarial review)
- Public policy position registry (housing + climate seed data)
- Immutable JSONL audit log
- Pre/post governance checks (rule-based, no LLM)

Out of scope for v0.1.0:
- Human approval workflow for position changes
- Tool Broker (search, data APIs)
- Multi-channel (web UI, messaging)
- Session memory
- Source document retrieval
- Admin endpoints
