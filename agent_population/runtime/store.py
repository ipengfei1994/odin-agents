"""Layer 3: SQLite state, memory and action log. Never writes Layer 1 Personas.

Tables
------
memories    episodic memory / interaction history (separate from persona)
states      mutable current_state per agent
action_log  one row per action, with a full context snapshot and prompt hash
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AgentStateStore:
    def __init__(self, db_path: str) -> None:
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = str(path)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_memories_agent ON memories(agent_id, id);
            CREATE TABLE IF NOT EXISTS states (
                agent_id TEXT PRIMARY KEY,
                current_state TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS action_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id TEXT NOT NULL,
                turn INTEGER NOT NULL,
                context_json TEXT NOT NULL,
                prompt_hash TEXT NOT NULL,
                model_id TEXT NOT NULL,
                persona_sha256 TEXT NOT NULL,
                action_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_actions_agent ON action_log(agent_id, turn);
            """
        )
        self.conn.commit()

    # --- memory -----------------------------------------------------------
    def append_memory(self, agent_id: str, content: str, kind: str = "episodic") -> None:
        self.conn.execute(
            "INSERT INTO memories(agent_id, kind, content, created_at) VALUES (?,?,?,?)",
            (agent_id, kind, content, _now()),
        )
        self.conn.commit()

    def get_memories(self, agent_id: str, limit: int = 6) -> list[dict[str, str]]:
        rows = self.conn.execute(
            "SELECT kind, content, created_at FROM memories WHERE agent_id=? ORDER BY id DESC LIMIT ?",
            (agent_id, limit),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def clear_memories(self, agent_id: str | None = None) -> None:
        if agent_id:
            self.conn.execute("DELETE FROM memories WHERE agent_id=?", (agent_id,))
        else:
            self.conn.execute("DELETE FROM memories")
        self.conn.commit()

    # --- mutable state ----------------------------------------------------
    def get_state(self, agent_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT current_state FROM states WHERE agent_id=?", (agent_id,)).fetchone()
        return json.loads(row["current_state"]) if row else {"turn": 0}

    def set_state(self, agent_id: str, state: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO states(agent_id, current_state) VALUES (?,?) "
            "ON CONFLICT(agent_id) DO UPDATE SET current_state=excluded.current_state",
            (agent_id, json.dumps(state, ensure_ascii=False)),
        )
        self.conn.commit()

    # --- action log -------------------------------------------------------
    def log_action(
        self,
        *,
        agent_id: str,
        turn: int,
        context: dict[str, Any],
        prompt_hash: str,
        model_id: str,
        persona_sha256: str,
        action: dict[str, Any],
    ) -> None:
        self.conn.execute(
            "INSERT INTO action_log(agent_id, turn, context_json, prompt_hash, model_id, "
            "persona_sha256, action_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                agent_id,
                turn,
                json.dumps(context, ensure_ascii=False, sort_keys=True),
                prompt_hash,
                model_id,
                persona_sha256,
                json.dumps(action, ensure_ascii=False),
                _now(),
            ),
        )
        self.conn.commit()

    def get_actions(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        if agent_id:
            rows = self.conn.execute(
                "SELECT * FROM action_log WHERE agent_id=? ORDER BY id", (agent_id,)
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM action_log ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def assert_persona_unchanged(self, agent_id: str, persona_sha256: str) -> bool:
        """Verify every logged action for this agent used the same Persona hash."""
        rows = self.conn.execute(
            "SELECT DISTINCT persona_sha256 FROM action_log WHERE agent_id=?", (agent_id,)
        ).fetchall()
        return all(row["persona_sha256"] == persona_sha256 for row in rows)

    def clear_actions(self) -> None:
        self.conn.execute("DELETE FROM action_log")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()


__all__ = ["AgentStateStore"]
