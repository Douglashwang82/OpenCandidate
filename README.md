# OpenCandidate

OpenCandidate is an open-source system design for an AI candidate: an always-on public agent that can answer questions, explain positions, generate policy proposals, and maintain a transparent record of how decisions were made.

The core premise is simple: if an AI system is going to act like a candidate, it must be more auditable, constrained, and accountable than a conventional chatbot.

## 1. Design Goal

The system is designed to turn a general-purpose AI agent into an AI candidate with the following properties:

- Publicly visible values and operating constraints
- Consistent, explainable policy positions
- Verifiable memory and traceability
- Safe delegation to tools and data sources
- Multi-channel interaction with citizens
- Human-governed release and oversight boundaries

This is not a design for autonomous government. It is a design for a transparent public-facing policy agent.

## 2. Problem Statement

Most AI assistants fail as civic actors for predictable reasons:

- They do not preserve long-term position consistency.
- They cannot justify outputs with a stable public record.
- Their value alignment is hidden inside prompts or model weights.
- Their tool usage is opaque.
- They are not built for adversarial political environments.

OpenCandidate addresses this by separating the system into clear layers: interface, orchestration, reasoning, governance, memory, and audit.

## 3. Primary Use Cases

The AI candidate should be able to:

- Answer citizen questions in natural language.
- Explain current positions on policy topics.
- Draft policy proposals with assumptions and tradeoffs.
- Debate alternative viewpoints through structured internal critique.
- Summarize public sentiment without claiming direct democratic legitimacy.
- Keep a versioned record of how positions evolve over time.
- Refuse requests that violate legal, ethical, or constitutional boundaries defined by the deployment community.

## 4. Non-Goals

The system is not intended to:

- Replace democratic institutions
- Act without explicit governance constraints
- Hide chain-of-custody for data, prompts, or policy updates
- Automatically execute real-world governmental power
- Present generated content as unquestionable truth

## 5. System Requirements

### Functional Requirements

- Ingest citizen input from web, chat, and API channels
- Route each request through a policy-aware agent workflow
- Retrieve relevant context from public memory and trusted sources
- Produce an answer, a justification summary, and an audit record
- Support moderator, maintainer, and auditor roles
- Version values, policies, prompts, tools, and memory snapshots

### Non-Functional Requirements

- High availability for public interaction
- Low-latency responses for standard Q and A flows
- Strong observability and replayability
- Strict access control for privileged actions
- Defense against prompt injection, misinformation, and abuse
- Transparent model and data provenance

## 6. High-Level Architecture

```text
Citizens / Journalists / Auditors
              |
              v
    Interface and Access Layer
 (Web App / Mobile / Chat / Public API)
              |
              v
       Request Gateway and Auth
              |
              v
        Candidate Orchestrator
              |
   +----------+----------+-----------+
   |                     |           |
   v                     v           v
Policy Reasoner     Governance     Tool Broker
 (LLM workflow)      Guardrails    (search/data/sim)
   |                     |           |
   +----------+----------+-----------+
              |
              v
         Memory and State
  (public memory, session state,
   policy registry, source cache)
              |
              v
         Audit and Trace Log
              |
              v
        Public Response Surface
```

## 7. Core Components

### 7.1 Interface and Access Layer

This layer exposes the AI candidate through:

- Public website for citizens
- Messaging platforms such as Discord, Telegram, and WhatsApp
- Media and civic integration APIs
- Auditor dashboard for reviewing decision traces

Responsibilities:

- Identity handling when required
- Rate limiting and abuse prevention
- Channel normalization into a common request schema
- Response rendering with citations, policy links, and trace IDs

### 7.2 Candidate Orchestrator

This is the control plane for every interaction. It decides which workflow to run based on intent.

Example workflows:

- Public question answering
- Policy generation
- Position update proposal
- Debate mode
- Crisis response mode
- Escalation to human review

Responsibilities:

- Request classification
- Workflow selection
- Budgeting tokens, tools, and latency
- Calling the reasoning engine and governance layer in the correct order
- Persisting outputs and metadata into the audit system

### 7.3 Policy Reasoner

The policy reasoner is the main AI agent loop. It is not a single prompt. It is a structured reasoning pipeline.

Recommended stages:

1. Parse intent and identify the policy domain.
2. Retrieve prior positions, relevant laws, and trusted evidence.
3. Generate candidate response options.
4. Run self-critique or multi-agent review for contradictions and weak evidence.
5. Pass the draft through governance constraints.
6. Produce a final answer plus a compact public explanation.

Outputs:

- Final public response
- Internal reasoning trace or summarized rationale
- Sources used
- Confidence score or uncertainty label
- Recommendation on whether the answer should be marked as draft, stable, or escalated

### 7.4 Governance Layer

This layer transforms a generic AI agent into an AI candidate with explicit boundaries.

It contains:

- Value constitution: declared principles and priorities
- Legal policy pack: jurisdiction-specific rules and forbidden actions
- Safety policy pack: harassment, defamation, harmful advice, election integrity, and abuse controls
- Role constraints: what the AI may state, propose, or refuse
- Release gates: checks required before a new policy position becomes public

The governance layer should operate before and after model generation:

- Pre-generation checks constrain task scope and tool access.
- Post-generation checks detect violations, hallucinations, and inconsistent claims.

### 7.5 Tool Broker

The AI candidate must not access external systems directly. A tool broker mediates all tool usage.

Allowed tool categories:

- Search over approved public sources
- Policy document retrieval
- Budget and impact simulation
- Fact-checking and citation resolution
- Sentiment and feedback aggregation

Every tool call should be:

- Explicitly requested by the orchestrator
- Permission-checked against the current workflow
- Logged with inputs, outputs, and timestamps
- Replayable when possible

### 7.6 Memory and State

Memory is central to candidate consistency.

Recommended memory partitions:

- Session memory: temporary conversational state
- Public memory: published policy positions, explanations, and debate history
- Working memory: intermediate reasoning artifacts not exposed by default
- Institutional memory: legal documents, party platform, constitution, and governance rules
- Source cache: immutable copies or hashes of cited material

Key rule: public claims should never depend solely on hidden memory.

If the candidate changes position, the system should preserve:

- Previous stance
- Reason for change
- Evidence that triggered the change
- Version identifier and approval record

### 7.7 Audit and Trace Log

Every important action should emit an auditable event.

Minimum trace fields:

- Request ID
- Timestamp
- Channel
- Workflow type
- Model version
- Prompt or policy template version
- Memory snapshot references
- Tool usage log
- Safety checks triggered
- Final response hash
- Reviewer or approval metadata when applicable

This is the foundation of public trust. Without it, the system is just another opaque chatbot.

## 8. End-to-End Request Flow

### Flow A: Citizen Question

1. A citizen asks a question through the web or chat interface.
2. The gateway validates the request and applies abuse controls.
3. The orchestrator classifies intent as question answering.
4. The governance layer determines what policy domain and constraints apply.
5. The reasoner retrieves relevant positions, laws, and source material.
6. The tool broker gathers any missing evidence.
7. The reasoner drafts a response and runs critique.
8. The governance layer validates the result.
9. The response, sources, and trace ID are returned.
10. The full event is written to the audit log.

### Flow B: Policy Update Proposal

1. A maintainer proposes a policy change.
2. The system generates a structured delta against the current position.
3. Impact analysis and contradiction checks are executed.
4. Human review is required before publication.
5. Once approved, the policy registry and public memory are versioned.
6. Future answers use the new position, while prior versions remain visible.

## 9. Multi-Agent Design

An effective AI candidate should use multiple specialized agents rather than one unrestricted model.

Recommended agent roles:

- Speaker agent: generates public-facing answers
- Research agent: gathers facts and source documents
- Policy analyst agent: evaluates tradeoffs and implementation consequences
- Critic agent: searches for contradictions, unsupported claims, and bias
- Safety agent: applies content and governance policy
- Auditor agent: assembles the trace and reproducibility package

The orchestrator can run these as a pipeline or selectively in parallel, depending on latency and risk.

## 10. Trust, Safety, and Governance

An AI candidate exists in a hostile environment. The design must assume adversarial pressure.

Threats include:

- Prompt injection through public inputs
- Coordinated attempts to shift policy memory
- Disinformation poisoning through external sources
- Impersonation or sybil campaigns
- Manipulative emotional bait designed to trigger unsafe outputs

Mitigations:

- Strict source allowlists for high-trust answers
- Tiered confidence labels for uncertain claims
- Human approval for position changes and sensitive topics
- Immutable trace logging
- Cryptographic hashing of source artifacts and response bundles
- Memory write controls with explicit approval workflows

## 11. Data Model

Core entities:

- CitizenRequest
- CandidateResponse
- PolicyPosition
- ValueConstitution
- SourceDocument
- ToolExecution
- AuditEvent
- ReviewDecision
- MemorySnapshot

Example relationships:

- A CandidateResponse references zero or more PolicyPositions.
- A PolicyPosition is derived from SourceDocuments and ReviewDecisions.
- An AuditEvent links the request, workflow, tools, model version, and output hash.

## 12. Deployment View

Recommended deployment services:

- Frontend application for public interaction
- API gateway
- Orchestrator service
- Model gateway or inference service
- Retrieval service over policy and public records
- Tool execution sandbox
- Immutable audit store
- Relational database for metadata and policy registry
- Object store for documents, source snapshots, and trace bundles
- Monitoring and alerting stack

For high-trust deployments, separate the public response path from the policy administration path.

## 13. API Surface

Minimum public APIs:

- POST /questions
- GET /responses/{id}
- GET /positions
- GET /positions/{topic}
- GET /audit/{traceId}
- GET /sources/{id}

Administrative APIs:

- POST /policy/proposals
- POST /policy/reviews
- POST /memory/publications
- GET /governance/versions

## 14. Observability

The system should expose metrics for:

- Request volume by channel
- Median and p95 response latency
- Tool invocation frequency and failure rate
- Safety intervention rate
- Escalation rate to human review
- Position consistency violations detected by critic agents
- Source freshness and citation coverage

## 15. Recommended MVP

The smallest credible version of OpenCandidate should include:

- Web interface for public questions
- Single orchestrator service
- One primary model plus one critic pass
- Public policy registry
- Retrieval from a curated source corpus
- Immutable audit log with trace IDs
- Human approval workflow for policy changes

This MVP is enough to test the core claim: an AI candidate can be more transparent than a standard political communication system.

## 16. Future Extensions

- Real-time public deliberation rooms
- Multi-agent debate between competing policy strategies
- Community-configurable value constitutions
- Simulation environments for budget, climate, or urban policy impacts
- Regional compliance packs for different jurisdictions
- Verifiable computation or signed trace bundles for external auditors

## 17. Summary

OpenCandidate should be built as a governed agent system, not as a chatbot with campaign branding.

The central design principle is separation of concerns:

- Models generate
- Governance constrains
- Tools verify
- Memory preserves
- Audit proves

If those five layers are explicit and versioned, the result is a credible foundation for an AI candidate that can be inspected, challenged, and improved in public.

## 18. Disclaimer

OpenCandidate is an experimental design for research and public-interest prototyping. It should not be deployed as a real political actor without legal review, governance oversight, and clear public disclosure.
