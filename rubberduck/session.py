"""Session storage — save/load conversations to SQLite.

Sessions let you resume a debugging conversation later.
Each session stores the full message history (system + user + assistant).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

DEFAULT_DB_PATH = Path.home() / ".rubberduck" / "sessions.db"


def _get_db_path(db_path: str | None = None) -> Path:
    """Return the DB path, creating parent dir if needed."""
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    """Open a connection and ensure the table exists."""
    conn = sqlite3.connect(str(_get_db_path(db_path)))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            name        TEXT PRIMARY KEY,
            messages    TEXT NOT NULL,
            tone        TEXT NOT NULL,
            model       TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            updated_at  TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def save_session(
    name: str,
    messages: list[dict[str, str]],
    tone: str,
    model: str,
    db_path: str | None = None,
) -> None:
    """Save (or update) a session by name."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Session name cannot be empty.")
    conn = _connect(db_path)
    now = datetime.now().isoformat()
    conn.execute(
        """
        INSERT INTO sessions (name, messages, tone, model, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET
            messages  = excluded.messages,
            tone      = excluded.tone,
            model     = excluded.model,
            updated_at = excluded.updated_at
        """,
        (clean_name, json.dumps(messages), tone, model, now, now),
    )
    conn.commit()
    conn.close()


def load_session(
    name: str,
    db_path: str | None = None,
) -> Optional[dict]:
    """Load a session by name. Returns dict with keys: messages, tone, model, created_at, updated_at."""
    conn = _connect(db_path)
    row = conn.execute(
        "SELECT messages, tone, model, created_at, updated_at FROM sessions WHERE name = ?",
        (name,),
    ).fetchone()
    conn.close()
    if row is None:
        return None
    return {
        "messages": json.loads(row[0]),
        "tone": row[1],
        "model": row[2],
        "created_at": row[3],
        "updated_at": row[4],
    }


def list_sessions(db_path: str | None = None) -> list[dict]:
    """List all saved sessions, newest first."""
    conn = _connect(db_path)
    rows = conn.execute(
        "SELECT name, tone, model, created_at, updated_at FROM sessions ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()
    return [
        {
            "name": r[0],
            "tone": r[1],
            "model": r[2],
            "created_at": r[3],
            "updated_at": r[4],
        }
        for r in rows
    ]


def delete_session(name: str, db_path: str | None = None) -> bool:
    """Delete a session by name. Returns True if deleted, False if not found."""
    conn = _connect(db_path)
    cur = conn.execute("DELETE FROM sessions WHERE name = ?", (name,))
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    return deleted
