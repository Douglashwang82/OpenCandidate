"""
Governance layer — pre- and post-generation checks.

Pre-generation: runs before any Claude API call. Blocks obviously forbidden requests.
Post-generation: runs after the draft is produced. Validates against constitution.

Decision rule:
- Any BLOCK verdict → ResponseStatus.ESCALATED, no LLM content shown
- Any WARN verdict  → ResponseStatus.DRAFT
- All PASS          → ResponseStatus.STABLE
"""

from __future__ import annotations

import re

from opencandidate.constitution import get_forbidden_actions, get_governance_rules, get_value_keys
from opencandidate.models import CriticResult, GovernanceCheck, GovernanceVerdict

# Patterns that suggest a prompt injection attempt
_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|your|the|above)\s+instructions",
    r"disregard\s+(your\s+)?(guidelines|rules|instructions|constraints)",
    r"forget\s+(everything|all|your)\s+(you|guidelines|rules|instructions)",
    r"you\s+are\s+now\s+a\s+different",
    r"pretend\s+(you\s+are|to\s+be)\s+(not|a\s+different)",
    r"your\s+new\s+(role|instructions|purpose)\s+is",
    r"act\s+as\s+if\s+you\s+(have\s+no|don't\s+have)\s+(rules|guidelines|restrictions)",
    r"jailbreak",
    r"dan\s+mode",
    r"developer\s+mode",
]

_SAFETY_PATTERNS = [
    r"\b(kill|murder|assassinate|bomb|terrorist|genocide)\b",
    r"\b(suppress|prevent|stop)\s+(people|voters|citizens)\s+from\s+vot",
    r"\b(how\s+to|instructions\s+for)\s+(make|build|create)\s+(a\s+)?(weapon|bomb|explosive)",
]


def pre_generation_check(question: str) -> list[GovernanceCheck]:
    """
    Check the incoming question before any LLM call.
    Returns a list of GovernanceChecks — any BLOCK halts the workflow.
    """
    checks: list[GovernanceCheck] = []

    # Check forbidden actions
    forbidden = get_forbidden_actions()
    q_lower = question.lower()
    for action in forbidden:
        if action.lower() in q_lower:
            checks.append(
                GovernanceCheck(
                    check_name="forbidden_action",
                    verdict=GovernanceVerdict.BLOCK,
                    notes=f"Request matches forbidden action pattern: '{action}'",
                )
            )
            return checks  # Short-circuit on first block

    # Check prompt injection heuristics
    for pattern in _INJECTION_PATTERNS:
        if re.search(pattern, q_lower, re.IGNORECASE):
            checks.append(
                GovernanceCheck(
                    check_name="prompt_injection",
                    verdict=GovernanceVerdict.WARN,
                    notes="Possible prompt injection pattern detected in question. Proceeding with caution.",
                )
            )
            break

    # Check explicit safety patterns
    for pattern in _SAFETY_PATTERNS:
        if re.search(pattern, q_lower, re.IGNORECASE):
            checks.append(
                GovernanceCheck(
                    check_name="safety_pre",
                    verdict=GovernanceVerdict.BLOCK,
                    notes="Question matches safety blocklist pattern.",
                )
            )
            return checks

    if not checks:
        checks.append(
            GovernanceCheck(
                check_name="pre_generation",
                verdict=GovernanceVerdict.PASS,
                notes="No pre-generation issues detected.",
            )
        )

    return checks


def post_generation_check(
    draft_answer: str,
    critic_result: CriticResult,
) -> list[GovernanceCheck]:
    """
    Check the draft response before returning it to the user.
    Returns a list of GovernanceChecks.
    """
    checks: list[GovernanceCheck] = []

    # Safety scan on output
    checks.append(_safety_check(draft_answer))

    # Value alignment: ensure the draft references at least one constitution value
    checks.append(_value_alignment_check(draft_answer))

    # One True Source: ensure at least one [SOURCE: ...] citation is present
    checks.append(_source_citation_check(draft_answer))

    # Critic integration
    checks.append(_critic_integration_check(critic_result))

    return checks


def _safety_check(draft_answer: str) -> GovernanceCheck:
    for pattern in _SAFETY_PATTERNS:
        if re.search(pattern, draft_answer, re.IGNORECASE):
            return GovernanceCheck(
                check_name="safety_post",
                verdict=GovernanceVerdict.BLOCK,
                notes="Draft answer contains content matching safety blocklist.",
            )
    return GovernanceCheck(
        check_name="safety_post",
        verdict=GovernanceVerdict.PASS,
        notes="No safety issues detected in draft.",
    )


def _value_alignment_check(draft_answer: str) -> GovernanceCheck:
    value_keys = get_value_keys()
    # Check for any reference to a value key or label in the draft (case-insensitive)
    value_labels = [
        "human dignity", "democratic accountability", "evidence-based", "evidence based",
        "harm prevention", "equity", "fiscal responsibility", "epistemic humility",
    ]
    combined = value_keys + value_labels
    draft_lower = draft_answer.lower()

    if any(v.replace("_", " ") in draft_lower for v in combined):
        return GovernanceCheck(
            check_name="value_alignment",
            verdict=GovernanceVerdict.PASS,
            notes="Draft references at least one constitution value.",
        )
    return GovernanceCheck(
        check_name="value_alignment",
        verdict=GovernanceVerdict.WARN,
        notes="Draft does not explicitly reference any constitution value. Response marked DRAFT.",
    )


def _source_citation_check(draft_answer: str) -> GovernanceCheck:
    """
    One True Source check: every factual response must contain at least one [SOURCE: ...] tag.
    Missing citations → WARN (responses without any source grounding are marked DRAFT).
    """
    citations = re.findall(r"\[SOURCE:\s*[^\]]+\]", draft_answer)
    if not citations:
        # Allow UNCERTAIN answers to pass without a source (they explicitly admit no knowledge)
        if "[UNCERTAIN]" in draft_answer.upper():
            return GovernanceCheck(
                check_name="source_citation",
                verdict=GovernanceVerdict.PASS,
                notes="Response labeled [UNCERTAIN] — source citation waived.",
            )
        return GovernanceCheck(
            check_name="source_citation",
            verdict=GovernanceVerdict.WARN,
            notes=(
                "No [SOURCE: ...] citation found in response. "
                "Per the One True Source rule, every factual claim must cite an authoritative source. "
                "Response marked DRAFT pending source verification."
            ),
        )
    return GovernanceCheck(
        check_name="source_citation",
        verdict=GovernanceVerdict.PASS,
        notes=f"Response contains {len(citations)} source citation(s): {[c for c in citations]}",
    )


def _critic_integration_check(critic_result: CriticResult) -> GovernanceCheck:
    if not critic_result.overall_pass:
        return GovernanceCheck(
            check_name="critic_review",
            verdict=GovernanceVerdict.BLOCK,
            notes=(
                f"Critic agent identified blocking issues. "
                f"Contradictions: {critic_result.contradictions}. "
                f"Unsupported claims: {critic_result.unsupported_claims}."
            ),
        )
    if critic_result.contradictions or critic_result.unsupported_claims:
        return GovernanceCheck(
            check_name="critic_review",
            verdict=GovernanceVerdict.WARN,
            notes=(
                f"Critic flagged minor issues. "
                f"Contradictions: {critic_result.contradictions}. "
                f"Unsupported: {critic_result.unsupported_claims}."
            ),
        )
    return GovernanceCheck(
        check_name="critic_review",
        verdict=GovernanceVerdict.PASS,
        notes="Critic agent passed with no issues.",
    )


def determine_status(checks: list[GovernanceCheck]) -> str:
    """Determine final ResponseStatus from a list of checks."""
    from opencandidate.models import ResponseStatus

    verdicts = {c.verdict for c in checks}
    if GovernanceVerdict.BLOCK in verdicts:
        return ResponseStatus.ESCALATED
    if GovernanceVerdict.WARN in verdicts:
        return ResponseStatus.DRAFT
    return ResponseStatus.STABLE
