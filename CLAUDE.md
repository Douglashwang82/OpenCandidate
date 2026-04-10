# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

OpenCandidate is a system design for an AI-powered public policy agent — an "AI candidate" that can answer citizen questions, explain policy positions, generate proposals, and maintain a transparent, auditable record of all decisions. It is not a chatbot; it is a governed agent system.

## Core Design Principle

**Separation of concerns across five explicit layers:**

- **Models generate** — LLMs produce responses
- **Governance constrains** — pre/post-generation safety and policy checks
- **Tools verify** — all external data access goes through a mediated tool broker
- **Memory preserves** — versioned, partitioned state with public accountability
- **Audit proves** — every significant action emits an immutable trace event
- **Spec-Driven development** — every implementation need to update ./docs/SPEC.md first
- **Change-Driven development** — inspect the changelog before making any change (prevents duplicate work, detects conflicts with prior decisions), append an entry to the changelog after the change (creates a continuous audit trail)

## Architecture

```
Interface Layer (web, chat, API)
        ↓
Request Gateway + Auth
        ↓
Candidate Orchestrator (workflow routing)
   ↙          ↓          ↘
Policy      Governance   Tool Broker
Reasoner    Guardrails   (search/data/sim)
   ↘          ↓          ↙
        Memory & State
              ↓
        Audit & Trace Log
              ↓
        Public Response
```

### Key Components

**Candidate Orchestrator** — control plane; classifies intent and selects workflows (Q&A, policy generation, debate mode, escalation, etc.); budgets tokens/tools/latency; ensures audit persistence.

**Policy Reasoner** — structured multi-stage pipeline (not a single prompt): parse intent → retrieve context → generate options → self-critique → governance check → finalize with explanation.

**Governance Layer** — runs before and after model generation; contains value constitution, legal policy packs, safety controls, and release gates for policy changes. This is what makes the agent a "candidate" rather than a chatbot.

**Tool Broker** — mediates all external access; every tool call is permission-checked, logged, and replayable. No component calls external systems directly.

**Memory Partitions**: session (ephemeral), public (published positions + debate history), working (intermediate artifacts), institutional (laws/platform/constitution), source cache (immutable cited material).

**Audit Log** — minimum fields per event: request ID, timestamp, channel, workflow type, model version, prompt/policy template version, memory snapshot refs, tool usage, safety checks triggered, response hash, reviewer metadata.

### Multi-Agent Design

Recommended specialized agent roles operating under the orchestrator:
- **Speaker** — generates public-facing answers
- **Research** — gathers facts and source documents
- **Policy Analyst** — evaluates tradeoffs and implementation consequences
- **Critic** — checks for contradictions, unsupported claims, and bias
- **Safety** — applies content and governance policy
- **Auditor** — assembles trace and reproducibility packages

## Data Model

Core entities: `CitizenRequest`, `CandidateResponse`, `PolicyPosition`, `ValueConstitution`, `SourceDocument`, `ToolExecution`, `AuditEvent`, `ReviewDecision`, `MemorySnapshot`.

Key relationship: `CandidateResponse` → `PolicyPosition` → `SourceDocument` + `ReviewDecision`. Every `AuditEvent` links request, workflow, tools, model version, and output hash.

## API Surface

Public:
- `POST /questions`
- `GET /responses/{id}`
- `GET /positions`, `GET /positions/{topic}`
- `GET /audit/{traceId}`
- `GET /sources/{id}`

Admin (human-gated):
- `POST /policy/proposals`, `POST /policy/reviews`
- `POST /memory/publications`
- `GET /governance/versions`

## MVP Scope

The smallest credible implementation includes: web interface for public questions, single orchestrator service, one primary model + one critic pass, public policy registry, retrieval from curated source corpus, immutable audit log with trace IDs, and human approval workflow for policy changes.

## Security Assumptions

The system operates in an adversarial environment. Design must account for: prompt injection via public input, coordinated memory manipulation, disinformation poisoning, and sybil/impersonation attacks. Mitigations: source allowlists, tiered confidence labels, human approval for position changes, immutable logging, cryptographic hashing of source artifacts.

## Disclaimer

This is an experimental research prototype. It must not be deployed as a real political actor without legal review, governance oversight, and clear public disclosure.
