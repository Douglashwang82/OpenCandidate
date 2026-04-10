# Changelog

All significant changes to OpenCandidate are documented here.
Format: [version] - date, then Added / Changed / Removed sections.

---

## [0.1.2] - 2026-04-10

### Added — Conversation Memory (Dialog Attribution)

- **models.py** — new `ConversationTurn` model (turn_id, session_id, turn_number, speaker,
  content, timestamp); new `speaker_name: str = "citizen"` field on `CitizenRequest` for
  per-turn attribution. All existing callers unaffected (default value).

- **memory.py** — new `conversation_turns` SQLite table (turn_id PK, session_id, turn_number,
  speaker, content, timestamp) with indexes on session_id and (session_id, turn_number).
  Added to `init_db()` via `executescript(CREATE_CONVERSATION_TABLE)`. New functions:
  - `save_turn(session_id, speaker, content) → ConversationTurn` — auto-increments turn_number
  - `get_session_history(session_id, limit=20) → list[ConversationTurn]` — returns most recent
    N turns, oldest-first (subquery DESC LIMIT, re-ordered ASC)

- **reasoner.py** — `_build_messages()` helper: converts `list[ConversationTurn]` + current
  question into a strict alternating user/assistant messages array for the Anthropic API.
  Consecutive same-role turns (e.g. User_A then User_B before agent reply) are merged into
  a single user message. `generate_draft()` and `critic_pass()` now accept `history` param;
  `run_policy_reasoner()` accepts `history` and threads it + `request.speaker_name` through.
  Speaker prompt updated: rule 6 now instructs agent to acknowledge conflicting speakers by
  name and resolve against the canonical source.

- **orchestrator.py** — `handle_request()` now loads session history before governance check
  (`get_session_history(request.session_id, limit=20)`) and persists both turns after audit
  emission (`save_turn` for user question then agent answer). Memory failure never corrupts
  audit trail (save happens after `emit_audit_event`).

- **api.py** — `QuestionPayload` gains `speaker_name: str = "citizen"`. New endpoint:
  `GET /sessions/{session_id}/history?limit=20` returns `{session_id, turns: [...]}` or 404.

- **cli.py** — `ask` subcommand gains `--session <id>` and `--speaker <name>` flags. Session
  header printed when session is active. `cmd_ask()` signature extended with defaults.

- **tests/test_memory.py** — 6 new conversation memory tests: save_turn creates turn, turn
  numbers increment, history ordered oldest-first, limit returns most recent N, sessions
  isolated, empty session returns [].

- **tests/test_api.py** — 3 new tests: POST /questions accepts speaker_name, GET
  /sessions/history returns 404 for unknown session, 200 with turns for known session.

---

## [0.1.1] - 2026-04-10

### Added — One True Source principle

- **constitution/values.yaml v1.1.0** — added "One True Source" governance rule:
  every factual claim must be tied to exactly one authoritative, verifiable source
  from the position's source list. Conflicting user views are acknowledged but resolved
  by the canonical source, not by opinion or popularity.

- **SourceDocument.canonical** (models.py) — new boolean field marks the single
  authoritative source for a position's primary claim.

- **PolicyPosition.sources** (models.py) — list of `SourceDocument` attached directly
  to each position; these are the only sources the Speaker agent may cite.

- **memory.py** — `sources` JSON column added to `policy_positions` table;
  automatic schema migration (ALTER TABLE) for existing DBs; `upsert_position()` now
  accepts a `sources: list[dict]` parameter; seed loader normalises source IDs.

- **positions/seed/housing.yaml** — 3 authoritative sources added:
  Urban Institute "Exclusionary Zoning" (canonical), HUD "Inclusionary Zoning", HUD "Worst Case Housing Needs 2021".

- **positions/seed/climate.yaml** — 3 authoritative sources added:
  IPCC AR6 Synthesis Report (canonical), IMF Fiscal Monitor: Climate Crossroads, DOE Industrial Decarbonization Roadmap.

- **reasoner.py** — `_format_positions()` now includes source list with [CANONICAL] tags;
  `_collect_all_sources()` flattens sources from all positions; `_parse_cited_sources()`
  extracts `[SOURCE: title]` tags from generated text and returns matching SourceDocuments.

- **reasoner.py Speaker prompt** — added One True Source rule: every factual claim must use
  `[SOURCE: <exact title>]` inline format; CANONICAL source must be cited for primary claim;
  conflicting user views resolved by citing the canonical source.

- **reasoner.py Critic prompt** — added checks for: factual claims missing `[SOURCE:]` tag,
  citations referencing sources not in the provided list (fabricated sources), and One True
  Source violations where conflicting views are not resolved by the canonical source.

- **governance.py** — new `_source_citation_check()` post-generation check: WARN if response
  contains no `[SOURCE:]` citations (unless labeled [UNCERTAIN]); PASS lists all citations found.
  `CandidateResponse.sources` is now populated with the parsed `SourceDocument` objects.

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
