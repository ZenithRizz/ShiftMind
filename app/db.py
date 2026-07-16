"""Minimal SQLite persistence for ShiftState.

Rather than a relational schema per entity (overkill for a single-shift MVP),
the whole shift graph is serialized to one JSON blob and stored under a
single row — simple, robust, and enough to satisfy the actual requirement:
state survives an app restart instead of evaporating.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "shiftmind.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS shift_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    payload TEXT NOT NULL
);
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(_SCHEMA)
    return conn


def save_state(payload: dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO shift_state (id, payload) VALUES (1, ?) "
            "ON CONFLICT(id) DO UPDATE SET payload = excluded.payload",
            (json.dumps(payload),),
        )


def load_state() -> dict[str, Any] | None:
    if not DB_PATH.exists():
        return None
    with _connect() as conn:
        row = conn.execute("SELECT payload FROM shift_state WHERE id = 1").fetchone()
    return json.loads(row[0]) if row else None


def clear_state() -> None:
    if not DB_PATH.exists():
        return
    with _connect() as conn:
        conn.execute("DELETE FROM shift_state WHERE id = 1")
