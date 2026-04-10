#!/usr/bin/env python3
"""
OpenCandidate CLI — Ask a policy question and get a grounded, auditable answer.

Usage:
    python cli.py "What is your position on affordable housing?"
    python cli.py --question "What is your climate policy?" --format json
    python cli.py --audit <trace_id>
"""

from __future__ import annotations

import argparse
import sys

from dotenv import load_dotenv

load_dotenv()


def cmd_ask(
    question: str,
    fmt: str,
    session_id: str | None = None,
    speaker_name: str = "citizen",
) -> None:
    from opencandidate.memory import init_db
    from opencandidate.models import CitizenRequest
    from opencandidate.orchestrator import handle_request

    init_db()
    request = CitizenRequest(
        question=question,
        channel="cli",
        session_id=session_id,
        speaker_name=speaker_name,
    )

    print(f"\n[Request ID: {request.request_id}]")
    if session_id:
        print(f"[Session: {session_id} | Speaker: {speaker_name}]")
    print(f"Question: {question}\n")
    print("Processing (Speaker + Critic agents running)...\n")

    response = handle_request(request)

    if fmt == "json":
        print(response.model_dump_json(indent=2))
        return

    width = 60
    print("=" * width)
    print(f"  STATUS:     {response.status.value.upper()}")
    print(f"  CONFIDENCE: {response.confidence.upper()}")
    print("=" * width)
    print()
    print(response.final_answer)
    print()
    print("-" * width)
    if response.rationale:
        print(f"Rationale: {response.rationale}")
    if response.positions_referenced:
        print(f"Positions: {', '.join(response.positions_referenced)}")

    warn_or_block = [c for c in response.governance_checks if c.verdict.value != "pass"]
    if warn_or_block:
        print()
        print("Governance flags:")
        for c in warn_or_block:
            print(f"  [{c.verdict.value.upper()}] {c.check_name}: {c.notes}")

    if response.critic_result.contradictions:
        print(f"\nCritic — contradictions: {response.critic_result.contradictions}")
    if response.critic_result.unsupported_claims:
        print(f"Critic — unsupported: {response.critic_result.unsupported_claims}")

    print()
    print(f"Trace ID:      {response.response_id}")
    print(f"Response hash: {response.response_hash[:24]}...")
    print()


def cmd_audit(trace_id: str, fmt: str) -> None:
    from opencandidate.audit import read_audit_event

    event = read_audit_event(trace_id)
    if not event:
        print(f"No audit event found for trace_id: {trace_id}", file=sys.stderr)
        sys.exit(1)

    if fmt == "json":
        print(event.model_dump_json(indent=2))
        return

    print(f"\nAudit Event: {event.event_id}")
    print(f"  Request ID:           {event.request_id}")
    print(f"  Timestamp:            {event.timestamp}")
    print(f"  Channel:              {event.channel}")
    print(f"  Workflow:             {event.workflow_type.value}")
    print(f"  Model:                {event.model_id}")
    print(f"  Constitution version: {event.constitution_version}")
    print(f"  Critic passed:        {event.critic_passed}")
    print(f"  Response hash:        {event.final_response_hash[:24]}...")
    print(f"  Positions snapshot:   {event.positions_snapshot}")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="OpenCandidate — AI policy agent CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    subparsers = parser.add_subparsers(dest="command")

    # ask subcommand
    ask_parser = subparsers.add_parser("ask", help="Ask a policy question")
    ask_parser.add_argument("question", nargs="?", help="The question to ask")
    ask_parser.add_argument("-q", "--question", dest="question_flag", help="Question (alternative)")
    ask_parser.add_argument("--format", choices=["text", "json"], default="text")
    ask_parser.add_argument(
        "--session", dest="session_id", default=None,
        help="Session ID for multi-turn conversation (reuse the same ID across turns)",
    )
    ask_parser.add_argument(
        "--speaker", dest="speaker_name", default="citizen",
        help="Your speaker name for attribution in conversation history (e.g. User_A)",
    )

    # audit subcommand
    audit_parser = subparsers.add_parser("audit", help="Look up an audit event")
    audit_parser.add_argument("trace_id", help="Trace ID (response_id or event_id)")
    audit_parser.add_argument("--format", choices=["text", "json"], default="text")

    # Default: treat first positional arg as a question (for ergonomics)
    args, remaining = parser.parse_known_args()

    if args.command == "ask":
        question = args.question or args.question_flag
        if not question and remaining:
            question = " ".join(remaining)
        if not question:
            ask_parser.print_help()
            sys.exit(1)
        cmd_ask(
            question, args.format,
            session_id=args.session_id,
            speaker_name=args.speaker_name,
        )

    elif args.command == "audit":
        cmd_audit(args.trace_id, args.format)

    else:
        # No subcommand: treat all args as a question
        if remaining or (hasattr(args, "question") and args.question):
            question = " ".join(remaining) if remaining else args.question
            cmd_ask(question, "text")
        else:
            parser.print_help()
            sys.exit(1)


if __name__ == "__main__":
    main()
