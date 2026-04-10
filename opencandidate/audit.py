"""
Append-only JSONL audit log.

One file per calendar day: audit_logs/audit_YYYYMMDD.jsonl
One JSON line per response. Never modified after write.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from opencandidate.models import AuditEvent

AUDIT_DIR = Path(__file__).parent.parent / "audit_logs"


def emit_audit_event(event: AuditEvent) -> Path:
    """Append the event to today's audit log file. Returns the file path."""
    AUDIT_DIR.mkdir(exist_ok=True)
    date_str = datetime.utcnow().strftime("%Y%m%d")
    log_file = AUDIT_DIR / f"audit_{date_str}.jsonl"

    with open(log_file, "a") as f:
        f.write(event.model_dump_json() + "\n")

    return log_file


def read_audit_event(event_id: str) -> Optional[AuditEvent]:
    """Scan recent log files for an event by event_id or response_id."""
    if not AUDIT_DIR.exists():
        return None

    for log_file in sorted(AUDIT_DIR.glob("audit_*.jsonl"), reverse=True):
        with open(log_file) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    if data.get("event_id") == event_id or data.get("response_id") == event_id:
                        return AuditEvent(**data)
                except (json.JSONDecodeError, Exception):
                    continue

    return None
