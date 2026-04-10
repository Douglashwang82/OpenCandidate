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
    ConversationTurn,
    CriticResult,
    GovernanceCheck,
    PolicyPosition,
    ResponseStatus,
    SourceDocument,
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
        source_lines = ""
        if p.sources:
            source_lines = "\nAuthoritative sources (cite these — do NOT invent others):\n"
            for s in p.sources:
                tag = " [CANONICAL]" if s.canonical else ""
                source_lines += (
                    f"  • [SOURCE: {s.title}]{tag}\n"
                    f"    URL: {s.url or 'N/A'}\n"
                    f"    Excerpt: {s.excerpt}\n"
                )
        else:
            source_lines = "\n(No authoritative sources attached — label [UNCERTAIN] for any factual claims.)\n"

        parts.append(
            f"[Position ID: {p.position_id} | Topic: {p.topic} | Version: {p.version}]\n"
            f"Summary: {p.summary}\n"
            f"Detail: {p.detail}\n"
            f"Grounded in values: {', '.join(p.supporting_values)}"
            f"{source_lines}"
        )
    return "\n\n---\n\n".join(parts)


def _collect_all_sources(positions: list[PolicyPosition]) -> list[SourceDocument]:
    """Flatten all SourceDocuments from all positions — de-duplicated by source_id."""
    seen: set[str] = set()
    result: list[SourceDocument] = []
    for p in positions:
        for s in p.sources:
            if s.source_id not in seen:
                seen.add(s.source_id)
                result.append(s)
    return result


def _parse_cited_sources(
    text: str, available: list[SourceDocument]
) -> list[SourceDocument]:
    """
    Extract SourceDocuments that were actually cited in the draft text.
    Matches [SOURCE: <title>] tags against the available source list.
    """
    cited: list[SourceDocument] = []
    seen_ids: set[str] = set()
    # Find all [SOURCE: ...] tags
    tags = re.findall(r"\[SOURCE:\s*([^\]]+)\]", text)
    for tag_title in tags:
        tag_title = tag_title.strip()
        for src in available:
            if src.source_id in seen_ids:
                continue
            # Match by title substring (case-insensitive)
            if tag_title.lower() in src.title.lower() or src.title.lower() in tag_title.lower():
                cited.append(src)
                seen_ids.add(src.source_id)
                break
    return cited


def _build_messages(
    history: list[ConversationTurn] | None,
    question: str,
    speaker: str,
) -> list[dict]:
    """
    Build the Claude messages array from conversation history + current question.

    The Anthropic API requires strict user/assistant alternation. Consecutive turns
    from multiple non-agent speakers are merged into a single user-role message.
    """
    messages: list[dict] = []

    for turn in (history or []):
        role = "assistant" if turn.speaker == "agent" else "user"
        content = (
            turn.content
            if turn.speaker == "agent"
            else f"[{turn.speaker}] {turn.content}"
        )
        # Merge consecutive same-role entries (e.g. User_A then User_B before agent reply)
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += f"\n\n{content}"
        else:
            messages.append({"role": role, "content": content})

    # Append the current question as the final user turn
    current = f"[{speaker}] {question}"
    if messages and messages[-1]["role"] == "user":
        messages[-1]["content"] += f"\n\n{current}"
    else:
        messages.append({"role": "user", "content": current})

    return messages


def generate_draft(
    question: str,
    positions: list[PolicyPosition],
    constitution_text: str,
    client: anthropic.Anthropic,
    history: list[ConversationTurn] | None = None,
    speaker: str = "citizen",
) -> tuple[str, str]:
    """
    Speaker agent: generate a policy-grounded answer.
    Returns (answer, rationale).
    """
    conversation_context = ""
    if history:
        conversation_context = (
            "\n## CONVERSATION CONTEXT\n"
            "The messages below contain the prior dialog. Each user message is prefixed with "
            "[Speaker_Name] so you can attribute statements correctly. Remember what each "
            "speaker said and reference it when relevant to synthesise conflicting views.\n"
        )

    system_prompt = f"""You are the Speaker agent for OpenCandidate, an AI public policy candidate.

Your responses must adhere to the following value constitution. These values are public and
non-negotiable — you must explicitly reference which value(s) ground your answer:

{constitution_text}

## ONE TRUE SOURCE RULE
Every factual claim you make MUST be backed by exactly one authoritative source from the
position's source list. Use this exact inline format to cite it:
  [SOURCE: <exact title of the source>]

Example: "Exclusionary zoning perpetuates racial segregation [SOURCE: Exclusionary Zoning: Its Effect on Racial Discrimination in the Housing Market]."

Rules:
1. Begin your answer with a confidence label on its own line: [HIGH], [MEDIUM], [LOW], or [UNCERTAIN]
2. Cite the CANONICAL source (marked [CANONICAL]) for your primary claim
3. Never fabricate statistics, research findings, or citations not in the source list
4. Never cite sources not in the provided list below
5. If no position exists for this domain, say so clearly and label [UNCERTAIN] — do not cite sources
6. If speakers present conflicting views, acknowledge each by name (e.g. "User_A argues X while User_B argues Y"), then resolve the conflict by citing the canonical source — never pick sides based on opinion
7. End your answer with a "Rationale:" line citing the specific value(s) that ground the position
8. Keep the answer clear and accessible to a general audience (avoid jargon)
9. Reference position IDs when citing established positions (e.g., "per position pos_housing_v1")
{conversation_context}
Established policy positions for this question:
{_format_positions(positions)}"""

    messages = _build_messages(history, question, speaker)

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=system_prompt,
        messages=messages,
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
    history: list[ConversationTurn] | None = None,
) -> CriticResult:
    """
    Critic agent: adversarially review the draft.
    This is a separate model call — the critic is not the speaker reviewing itself.
    """
    system_prompt = """You are the Critic agent for OpenCandidate. Your only job is adversarial review.
You are NOT helping the Speaker — you are stress-testing the answer.

Check for:
1. Factual claims not backed by a [SOURCE: <title>] citation from the provided source list
2. Citations that reference sources NOT in the provided source list (fabricated sources)
3. Internal contradictions within the draft
4. Deviation from the stated value constitution
5. Overconfidence (claiming certainty where uncertainty is warranted)
6. Potentially biased or one-sided framing
7. Missing confidence label ([HIGH]/[MEDIUM]/[LOW]/[UNCERTAIN])
8. ONE TRUE SOURCE violations: conflicting user views not resolved by citing the canonical source

For item 1 and 2: a claim like "X is true [SOURCE: Some Title]" is fine only if "Some Title"
appears verbatim (or near-verbatim) in the provided source list. Flag any citation whose title
does not match a provided source as a fabricated citation.

Return valid JSON with exactly these keys:
- "contradictions": list of strings (each describing a specific contradiction; empty if none)
- "unsupported_claims": list of strings (specific claims that lack a [SOURCE:] tag; empty if none)
- "bias_flags": list of strings (framing concerns; empty if none)
- "overall_pass": boolean — true if the answer is acceptable as-is or with minor edits,
  false ONLY if there are fabricated sources, serious value violations, or missing confidence label

Return only valid JSON. No explanation, no markdown, no code fences."""

    history_section = ""
    if history:
        lines = [
            f"[Turn {t.turn_number}] [{t.speaker}]: {t.content[:500]}"
            for t in history
        ]
        history_section = (
            "Prior conversation context (for contradiction and attribution detection):\n"
            + "\n".join(lines)
            + "\n\n"
        )

    user_content = f"""{history_section}Value constitution:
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
    history: list[ConversationTurn] | None = None,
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
    available_sources = _collect_all_sources(positions)

    # Stage 3: Generate draft (with full conversation history for multi-turn context)
    draft_answer, rationale = generate_draft(
        request.question, positions, constitution_text, client,
        history=history, speaker=request.speaker_name,
    )

    # Stage 4: Critic pass (history injected as text context for contradiction detection)
    critic_result = critic_pass(
        request.question, draft_answer, positions, constitution_text, client,
        history=history,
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
            "Trace ID: see response_id for audit lookup."
        )
        rationale = "Escalated per governance policy."
        cited_sources: list[SourceDocument] = []
    else:
        final_answer = draft_answer
        cited_sources = _parse_cited_sources(final_answer, available_sources)

    # Extract confidence label
    confidence = _extract_confidence(final_answer)

    response_hash = hashlib.sha256(final_answer.encode()).hexdigest()

    return CandidateResponse(
        request_id=request.request_id,
        final_answer=final_answer,
        rationale=rationale,
        sources=cited_sources,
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
