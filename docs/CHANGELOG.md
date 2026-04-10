# Changelog

All significant changes to OpenCandidate are documented here.
Format: [version] - date, then Added / Changed / Removed sections.

---

## [0.1.0] - 2026-04-10

### Added

- **docs/SPEC.md** — full implementation specification: data model tables, API surface,
  governance layer behavior, audit log schema, confidence label definitions, MVP scope

- **constitution/values.yaml** — canonical value constitution with 7 explicit values
  (human_dignity, democratic_accountability, evidence_based_reasoning, harm_prevention,
  equity, fiscal_responsibility, epistemic_humility), governance rules, and forbidden
  actions blocklist. Version 1.0.0.

- **opencandidate/constitution.py** — cached YAML loader; `get_values_text()`,
  `get_constitution_version()`, `get_governance_rules()`, `get_forbidden_actions()`

- **opencandidate/models.py** — Pydantic v2 data models for all core entities:
  CitizenRequest, PolicyPosition, SourceDocument, GovernanceCheck, CriticResult,
  CandidateResponse, AuditEvent. SHA-256 hash auto-computed on CandidateResponse.

- **opencandidate/audit.py** — append-only JSONL audit log (`audit_logs/audit_YYYYMMDD.jsonl`);
  `emit_audit_event()` and `read_audit_event()` (lookup by event_id or response_id)

- **opencandidate/memory.py** — SQLite policy position store (`positions/positions.db`);
  `init_db()` with seed loading, `get_positions_for_domain()`, `upsert_position()`
  (increments version, never deletes), `list_all_topics()`

- **positions/seed/housing.yaml** — seed position: zoning reform, inclusionary zoning,
  public investment, tenant protections. Grounded in equity, harm_prevention,
  evidence_based_reasoning, human_dignity.

- **positions/seed/climate.yaml** — seed position: carbon pricing, clean energy
  investment, just transition. Grounded in evidence_based_reasoning, harm_prevention,
  equity, epistemic_humility, fiscal_responsibility.

- **opencandidate/governance.py** — pre-generation checks (forbidden_action, prompt
  injection, safety patterns) and post-generation checks (safety scan, value alignment,
  critic integration); `determine_status()` maps verdicts to ResponseStatus

- **opencandidate/reasoner.py** — 4-stage Claude API pipeline:
  1. `parse_intent` — domain + intent classification
  2. `retrieve_context` — SQLite position lookup (no LLM)
  3. `generate_draft` — Speaker agent (constitution anchored, confidence-labeled)
  4. `critic_pass` — Critic agent (adversarial, separate LLM call)
  Finalization: ESCALATED on block, DRAFT on warn, STABLE on clean pass.

- **opencandidate/orchestrator.py** — `handle_request()` control plane: pre-governance →
  workflow classification → reasoner → audit emission

- **opencandidate/api.py** — FastAPI app: POST /questions, GET /positions,
  GET /positions/{topic}, GET /audit/{trace_id}

- **cli.py** — CLI entry point: `python cli.py "question"` or
  `python cli.py ask "question"` and `python cli.py audit <trace_id>`;
  `--format json` flag for machine-readable output

- **pyproject.toml** — Python package config, dependencies:
  anthropic, pydantic>=2, pyyaml, python-dotenv, fastapi, uvicorn

- **tests/** — pytest suite: test_models.py (UUID, hash), test_governance.py (block/warn/pass),
  test_memory.py (seed loading, versioning, unapproved exclusion), test_api.py (FastAPI
  TestClient, mocked LLM calls)
