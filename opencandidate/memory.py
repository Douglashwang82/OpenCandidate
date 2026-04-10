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

from opencandidate.models import ConversationTurn, PolicyPosition, SourceDocument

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
    sources           TEXT NOT NULL DEFAULT '[]',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    approved          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_topic    ON policy_positions(topic);
CREATE INDEX IF NOT EXISTS idx_approved ON policy_positions(approved);
"""

_MIGRATE_SOURCES_COLUMN = (
    "ALTER TABLE policy_positions ADD COLUMN sources TEXT NOT NULL DEFAULT '[]'"
)

CREATE_CONVERSATION_TABLE = """
CREATE TABLE IF NOT EXISTS conversation_turns (
    turn_id      TEXT PRIMARY KEY,
    session_id   TEXT NOT NULL,
    turn_number  INTEGER NOT NULL,
    speaker      TEXT NOT NULL,
    content      TEXT NOT NULL,
    timestamp    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_session_id   ON conversation_turns(session_id);
CREATE INDEX IF NOT EXISTS idx_session_turn ON conversation_turns(session_id, turn_number);
"""


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _row_to_position(row: sqlite3.Row) -> PolicyPosition:
    raw_sources = row["sources"] if "sources" in row.keys() else "[]"
    sources = [SourceDocument(**s) for s in json.loads(raw_sources or "[]")]
    return PolicyPosition(
        position_id=row["position_id"],
        topic=row["topic"],
        version=row["version"],
        summary=row["summary"],
        detail=row["detail"],
        supporting_values=json.loads(row["supporting_values"]),
        sources=sources,
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        approved=bool(row["approved"]),
    )


def init_db() -> None:
    """Create schema, migrate if needed, and load seeds if the table is empty."""
    conn = _connect()
    conn.executescript(CREATE_TABLE)
    conn.executescript(CREATE_CONVERSATION_TABLE)
    conn.commit()

    # Migration: add sources column to existing DBs that pre-date v1.1.0
    try:
        conn.execute(_MIGRATE_SOURCES_COLUMN)
        conn.commit()
    except sqlite3.OperationalError:
        pass  # Column already exists — that's fine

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

        # Normalise sources: inject a uuid source_id and retrieved_at if missing
        raw_sources = data.get("sources", [])
        normalised = []
        for s in raw_sources:
            if "source_id" not in s:
                s["source_id"] = str(uuid.uuid4())
            if "retrieved_at" not in s:
                s["retrieved_at"] = now
            if "excerpt" not in s:
                s["excerpt"] = ""
            normalised.append(s)

        conn.execute(
            """
            INSERT OR IGNORE INTO policy_positions
                (position_id, topic, version, summary, detail,
                 supporting_values, sources, created_at, updated_at, approved)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                position_id,
                topic,
                1,
                data["summary"],
                data["detail"],
                json.dumps(data.get("supporting_values", [])),
                json.dumps(normalised),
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
    sources: list[dict] | None = None,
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

    normalised_sources: list[dict] = []
    for s in (sources or []):
        if "source_id" not in s:
            s["source_id"] = str(uuid.uuid4())
        if "retrieved_at" not in s:
            s["retrieved_at"] = now
        if "excerpt" not in s:
            s["excerpt"] = ""
        normalised_sources.append(s)

    conn.execute(
        """
        INSERT INTO policy_positions
            (position_id, topic, version, summary, detail,
             supporting_values, sources, created_at, updated_at, approved)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            position_id,
            topic,
            next_version,
            summary,
            detail,
            json.dumps(supporting_values),
            json.dumps(normalised_sources),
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


# ── Conversation Memory ────────────────────────────────────────────────────────


def _row_to_turn(row: sqlite3.Row) -> ConversationTurn:
    return ConversationTurn(
        turn_id=row["turn_id"],
        session_id=row["session_id"],
        turn_number=row["turn_number"],
        speaker=row["speaker"],
        content=row["content"],
        timestamp=datetime.fromisoformat(row["timestamp"]),
    )


def save_turn(session_id: str, speaker: str, content: str) -> ConversationTurn:
    """
    Append a new turn to the session's conversation history.
    turn_number is auto-incremented per session.
    """
    conn = _connect()

    row = conn.execute(
        "SELECT MAX(turn_number) as max_t FROM conversation_turns WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    next_turn = (row["max_t"] or 0) + 1

    turn_id = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()

    conn.execute(
        """
        INSERT INTO conversation_turns (turn_id, session_id, turn_number, speaker, content, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (turn_id, session_id, next_turn, speaker, content, now),
    )
    conn.commit()
    conn.close()

    return ConversationTurn(
        turn_id=turn_id,
        session_id=session_id,
        turn_number=next_turn,
        speaker=speaker,
        content=content,
        timestamp=datetime.fromisoformat(now),
    )


def get_session_history(session_id: str, limit: int = 20) -> list[ConversationTurn]:
    """
    Return the most recent `limit` turns for a session, ordered oldest-first.
    Uses a subquery to select the tail (DESC), then re-orders chronologically (ASC).
    """
    conn = _connect()
    rows = conn.execute(
        """
        SELECT * FROM (
            SELECT * FROM conversation_turns
            WHERE session_id = ?
            ORDER BY turn_number DESC
            LIMIT ?
        ) ORDER BY turn_number ASC
        """,
        (session_id, limit),
    ).fetchall()
    conn.close()
    return [_row_to_turn(r) for r in rows]
