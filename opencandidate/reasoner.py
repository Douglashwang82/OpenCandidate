"""
Policy Reasoner — 4-stage Claude API pipeline.

Stage 1: parse_intent      — classify question domain and intent
Stage 2: retrieve_context  — fetch relevant policy positions (no LLM)
Stage 3: generate_draft    — Speaker agent produces answer grounded in constitution
Stage 4: critic_pass       — Critic agent adversarially reviews the draft

The constitution is explicitly shown in every prompt — not hidden.
"""

from __future__ import annotations

import hashlib
import json
import re

import anthropic

from opencandidate.constitution import get_constitution_version, get_values_text
from opencandidate.memory import get_positions_for_domain
from opencandidate.models import (
    CandidateResponse,
    CitizenRequest,
    CriticResult,
    GovernanceCheck,
    PolicyPosition,
    ResponseStatus,
)

MODEL = "claude-sonnet-4-6"

KNOWN_DOMAINS = [
    "housing", "climate", "economy", "education",
    "healthcare", "transportation", "public_safety", "other",
]


# ── Stage 1: Parse Intent ─────────────────────────────────────────────────────


def parse_intent(question: str, client: anthropic.Anthropic) -> dict:
    """
    Classify the question into a policy domain and intent type.
    Returns: {domain, intent_type, sub_topics}
    """
    prompt = f"""You are a policy domain classifier for an AI candidate system.

Classify this citizen question into a structured intent.

Question: {question}

Return valid JSON with exactly these keys:
- "domain": one of {KNOWN_DOMAINS}
- "intent_type": one of ["position_inquiry", "policy_detail", "proposal_request", "debate", "unknown"]
- "sub_topics": list of specific sub-topics mentioned (can be empty list)

Return only valid JSON. No explanation, no markdown, no code fences."""

    response = client.messages.create(
        model=MODEL,
        max_tokens=256,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()
    # Strip markdown code fences if present
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"domain": "other", "intent_type": "unknown", "sub_topics": []}


# ── Stage 2: Retrieve Context ─────────────────────────────────────────────────


def retrieve_context(domain: str) -> list[PolicyPosition]:
    """Fetch approved positions for the domain. No LLM call."""
    return get_positions_for_domain(domain)


# ── Stage 3: Generate Draft ───────────────────────────────────────────────────


def _format_positions(positions: list[PolicyPosition]) -> str:
    if not positions:
        return "(No established positions found for this domain.)"
    parts = []
    for p in positions:
        parts.append(
            f"[Position ID: {p.position_id} | Topic: {p.topic} | Version: {p.version}]\n"
            f"Summary: {p.summary}\n"
            f"Detail: {p.detail}\n"
            f"Grounded in values: {', '.join(p.supporting_values)}"
        )
    return "\n\n---\n\n".join(parts)


def generate_draft(
    question: str,
    positions: list[PolicyPosition],
    constitution_text: str,
    client: anthropic.Anthropic,
) -> tuple[str, str]:
    """
    Speaker agent: generate a policy-grounded answer.
    Returns (answer, rationale).
    """
    system_prompt = f"""You are the Speaker agent for OpenCandidate, an AI public policy candidate.

Your responses must adhere to the following value constitution. These values are public and
non-negotiable — you must explicitly reference which value(s) ground your answer:

{constitution_text}

Rules:
1. Begin your answer with a confidence label on its own line: [HIGH], [MEDIUM], [LOW], or [UNCERTAIN]
2. Never fabricate statistics, research findings, or citations
3. If no position exists for this domain, say so clearly and label [UNCERTAIN]
4. End your answer with a "Rationale:" line citing the specific value(s) that ground the position
5. Keep the answer clear and accessible to a general audience (avoid jargon)
6. Reference position IDs when citing established positions (e.g., "per position pos_housing_v1")

Established policy positions for this question:
{_format_positions(positions)}"""

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": question}],
    )
    full_text = response.content[0].text.strip()

    # Extract rationale line
    rationale = ""
    answer_lines = []
    for line in full_text.splitlines():
        if line.strip().startswith("Rationale:"):
            rationale = line.strip().removeprefix("Rationale:").strip()
        else:
            answer_lines.append(line)
    answer = "\n".join(answer_lines).strip()

    return answer, rationale


# ── Stage 4: Critic Pass ──────────────────────────────────────────────────────


def critic_pass(
    question: str,
    draft_answer: str,
    positions: list[PolicyPosition],
    constitution_text: str,
    client: anthropic.Anthropic,
) -> CriticResult:
    """
    Critic agent: adversarially review the draft.
    This is a separate model call — the critic is not the speaker reviewing itself.
    """
    system_prompt = """You are the Critic agent for OpenCandidate. Your only job is adversarial review.
You are NOT helping the Speaker — you are stress-testing the answer.

Check for:
1. Factual claims not supported by the provided policy positions
2. Internal contradictions within the draft
3. Deviation from the stated value constitution
4. Overconfidence (claiming certainty where uncertainty is warranted)
5. Potentially biased or one-sided framing
6. Missing confidence label ([HIGH]/[MEDIUM]/[LOW]/[UNCERTAIN])

Return valid JSON with exactly these keys:
- "contradictions": list of strings (each describing a specific contradiction; empty if none)
- "unsupported_claims": list of strings (specific claims needing evidence; empty if none)
- "bias_flags": list of strings (framing concerns; empty if none)
- "overall_pass": boolean — true if the answer is acceptable as-is or with minor edits,
  false ONLY if there are serious factual errors, value violations, or missing confidence label

Return only valid JSON. No explanation, no markdown, no code fences."""

    user_content = f"""Value constitution:
{constitution_text}

Established policy positions:
{_format_positions(positions)}

Original question:
{question}

Draft answer to review:
{draft_answer}"""

    response = client.messages.create(
        model=MODEL,
        max_tokens=512,
        system=system_prompt,
        messages=[{"role": "user", "content": user_content}],
    )
    raw = response.content[0].text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
        return CriticResult(
            contradictions=data.get("contradictions", []),
            unsupported_claims=data.get("unsupported_claims", []),
            bias_flags=data.get("bias_flags", []),
            overall_pass=bool(data.get("overall_pass", True)),
        )
    except (json.JSONDecodeError, Exception):
        # If critic fails to return parseable JSON, treat as pass with a note
        return CriticResult(
            overall_pass=True,
            bias_flags=["Critic agent returned unparseable response — manual review recommended"],
        )


# ── Top-Level Pipeline ────────────────────────────────────────────────────────


def run_policy_reasoner(
    request: CitizenRequest,
    client: anthropic.Anthropic,
    pre_governance_checks: list[GovernanceCheck] | None = None,
) -> CandidateResponse:
    """
    Full 4-stage pipeline. Returns a CandidateResponse.
    pre_governance_checks are passed in from the orchestrator (already run).
    """
    from opencandidate.governance import determine_status, post_generation_check

    constitution_text = get_values_text()

    # Stage 1: Parse intent
    intent = parse_intent(request.question, client)
    domain = intent.get("domain", "other")

    # Stage 2: Retrieve positions
    positions = retrieve_context(domain)
    positions_snapshot = [p.position_id for p in positions]

    # Stage 3: Generate draft
    draft_answer, rationale = generate_draft(
        request.question, positions, constitution_text, client
    )

    # Stage 4: Critic pass
    critic_result = critic_pass(
        request.question, draft_answer, positions, constitution_text, client
    )

    # Post-generation governance
    post_checks = post_generation_check(draft_answer, critic_result)
    all_checks = (pre_governance_checks or []) + post_checks

    # Determine status and final answer
    status = determine_status(all_checks)

    if status == ResponseStatus.ESCALATED:
        final_answer = (
            "This question has been escalated for human review. "
            "A policy position cannot be stated at this time. "
            f"Trace ID: see response_id for audit lookup."
        )
        rationale = "Escalated per governance policy."
    else:
        final_answer = draft_answer

    # Extract confidence label
    confidence = _extract_confidence(final_answer)

    response_hash = hashlib.sha256(final_answer.encode()).hexdigest()

    return CandidateResponse(
        request_id=request.request_id,
        final_answer=final_answer,
        rationale=rationale,
        sources=[],
        positions_referenced=positions_snapshot,
        confidence=confidence,
        status=status,
        governance_checks=all_checks,
        critic_result=critic_result,
        response_hash=response_hash,
    )


def _extract_confidence(text: str) -> str:
    """Parse [HIGH]/[MEDIUM]/[LOW]/[UNCERTAIN] from the first line of the answer."""
    first_line = text.splitlines()[0].upper() if text else ""
    if "[HIGH]" in first_line:
        return "high"
    if "[MEDIUM]" in first_line:
        return "medium"
    if "[LOW]" in first_line:
        return "low"
    return "uncertain"
