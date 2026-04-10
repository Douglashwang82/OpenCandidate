"""
Policy position store — SQLite-backed, versioned, never deletes.

DB lives at positions/positions.db
Seed data is loaded from positions/seed/*.yaml on first init_db() call.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml

from opencandidate.models import PolicyPosition

DB_PATH = Path(__file__).parent.parent / "positions" / "positions.db"
SEED_DIR = Path(__file__).parent.parent / "positions" / "seed"

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS policy_positions (
    position_id       TEXT PRIMARY KEY,
    topic             TEXT NOT NULL,
    version           INTEGER NOT NULL,
    summary           TEXT NOT NULL,
    detail            TEXT NOT NULL,
    supporting_values TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    approved          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_topic    ON policy_positions(topic);
CREATE INDEX IF NOT EXISTS idx_approved ON policy_positions(approved);
"""


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _row_to_position(row: sqlite3.Row) -> PolicyPosition:
    return PolicyPosition(
        position_id=row["position_id"],
        topic=row["topic"],
        version=row["version"],
        summary=row["summary"],
        detail=row["detail"],
        supporting_values=json.loads(row["supporting_values"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        approved=bool(row["approved"]),
    )


def init_db() -> None:
    """Create schema and load seeds if the table is empty."""
    conn = _connect()
    conn.executescript(CREATE_TABLE)
    conn.commit()

    cursor = conn.execute("SELECT COUNT(*) as cnt FROM policy_positions")
    count = cursor.fetchone()["cnt"]

    if count == 0:
        _load_seeds(conn)

    conn.close()


def _load_seeds(conn: sqlite3.Connection) -> None:
    if not SEED_DIR.exists():
        return

    now = datetime.utcnow().isoformat()

    for seed_file in sorted(SEED_DIR.glob("*.yaml")):
        with open(seed_file) as f:
            data = yaml.safe_load(f)

        topic = data["topic"]
        position_id = f"pos_{topic}_v1"

        conn.execute(
            """
            INSERT OR IGNORE INTO policy_positions
                (position_id, topic, version, summary, detail,
                 supporting_values, created_at, updated_at, approved)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                position_id,
                topic,
                1,
                data["summary"],
                data["detail"],
                json.dumps(data.get("supporting_values", [])),
                now,
                now,
                1 if data.get("approved", False) else 0,
            ),
        )

    conn.commit()


def get_positions_for_domain(domain: str) -> list[PolicyPosition]:
    """Return the latest approved position(s) for a given topic domain."""
    conn = _connect()
    rows = conn.execute(
        """
        SELECT * FROM policy_positions
        WHERE topic = ? AND approved = 1
        ORDER BY version DESC
        LIMIT 1
        """,
        (domain,),
    ).fetchall()
    conn.close()
    return [_row_to_position(r) for r in rows]


def get_position_by_id(position_id: str) -> Optional[PolicyPosition]:
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM policy_positions WHERE position_id = ?",
        (position_id,),
    ).fetchone()
    conn.close()
    return _row_to_position(row) if row else None


def upsert_position(
    topic: str,
    summary: str,
    detail: str,
    supporting_values: list[str],
    approved: bool = False,
) -> PolicyPosition:
    """Insert a new version for a topic. Old versions are retained."""
    conn = _connect()

    row = conn.execute(
        "SELECT MAX(version) as max_v FROM policy_positions WHERE topic = ?",
        (topic,),
    ).fetchone()
    next_version = (row["max_v"] or 0) + 1

    position_id = f"pos_{topic}_v{next_version}"
    now = datetime.utcnow().isoformat()

    conn.execute(
        """
        INSERT INTO policy_positions
            (position_id, topic, version, summary, detail,
             supporting_values, created_at, updated_at, approved)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            position_id,
            topic,
            next_version,
            summary,
            detail,
            json.dumps(supporting_values),
            now,
            now,
            1 if approved else 0,
        ),
    )
    conn.commit()
    conn.close()

    return get_position_by_id(position_id)  # type: ignore[return-value]


def list_all_topics() -> list[str]:
    """Return all distinct topics with at least one approved position."""
    conn = _connect()
    rows = conn.execute(
        "SELECT DISTINCT topic FROM policy_positions WHERE approved = 1 ORDER BY topic"
    ).fetchall()
    conn.close()
    return [r["topic"] for r in rows]
