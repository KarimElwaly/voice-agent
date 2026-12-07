"""Async SQLite repository for calls, troubleshooting tickets, suggestions, and handoffs."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS calls (
    call_id TEXT PRIMARY KEY,
    room_name TEXT NOT NULL,
    caller_identity TEXT NOT NULL,
    is_sip_call INTEGER NOT NULL DEFAULT 0,
    detected_language TEXT NOT NULL DEFAULT 'unknown',
    intent TEXT NOT NULL DEFAULT 'pending',
    active_sop_id TEXT,
    current_step INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    summary TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS call_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS troubleshooting_tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_code TEXT NOT NULL,
    call_id TEXT NOT NULL,
    sop_id TEXT NOT NULL,
    sop_title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    steps_completed INTEGER NOT NULL DEFAULT 0,
    total_steps INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    suggestion_code TEXT NOT NULL,
    call_id TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'unknown',
    category TEXT NOT NULL,
    summary TEXT NOT NULL,
    details TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'normal',
    webhook_status TEXT NOT NULL DEFAULT 'skipped',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS handoffs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handoff_code TEXT NOT NULL,
    call_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    target_extension TEXT NOT NULL,
    reason TEXT NOT NULL,
    summary TEXT NOT NULL,
    steps_tried_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class SupportDatabase:
    """Async SQLite store managing call sessions, SOP tickets, suggestions, and handoffs."""

    def __init__(self, db_path: Path | str = Path("data/support.db")) -> None:
        self.db_path = Path(db_path)

    async def initialize(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(SCHEMA_SQL)
            await db.commit()

    async def upsert_call(
        self,
        *,
        call_id: str | None = None,
        room_name: str,
        caller_identity: str,
        is_sip_call: bool = False,
        detected_language: str | None = None,
        intent: str | None = None,
        active_sop_id: str | None = None,
        current_step: int | None = None,
        status: str | None = None,
        summary: str | None = None,
        ended: bool = False,
    ) -> str:
        now = utc_now_iso()
        cid = call_id or f"CALL-{uuid.uuid4().hex[:8].upper()}"
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT call_id FROM calls WHERE call_id = ?", (cid,))
            row = await cur.fetchone()
            if row is None:
                await db.execute(
                    """
                    INSERT INTO calls (
                        call_id, room_name, caller_identity, is_sip_call,
                        detected_language, intent, active_sop_id, current_step,
                        status, summary, started_at, ended_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cid,
                        room_name,
                        caller_identity,
                        int(is_sip_call),
                        detected_language or "unknown",
                        intent or "pending",
                        active_sop_id,
                        current_step or 0,
                        status or "active",
                        summary or "",
                        now,
                        now if ended else None,
                        now,
                    ),
                )
            else:
                updates: list[str] = ["updated_at = ?"]
                params: list[Any] = [now]
                if detected_language is not None:
                    updates.append("detected_language = ?")
                    params.append(detected_language)
                if intent is not None:
                    updates.append("intent = ?")
                    params.append(intent)
                if active_sop_id is not None:
                    updates.append("active_sop_id = ?")
                    params.append(active_sop_id)
                if current_step is not None:
                    updates.append("current_step = ?")
                    params.append(current_step)
                if status is not None:
                    updates.append("status = ?")
                    params.append(status)
                if summary is not None:
                    updates.append("summary = ?")
                    params.append(summary)
                if ended:
                    updates.append("ended_at = ?")
                    params.append(now)
                params.append(cid)
                await db.execute(
                    f"UPDATE calls SET {', '.join(updates)} WHERE call_id = ?",
                    params,
                )
            await db.commit()
        return cid

    async def append_event(self, call_id: str, event_type: str, payload: dict[str, Any]) -> None:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO call_events (call_id, event_type, payload_json, created_at) "
                "VALUES (?, ?, ?, ?)",
                (call_id, event_type, json.dumps(payload, ensure_ascii=False), now),
            )
            await db.commit()

    async def create_ticket(
        self,
        *,
        call_id: str,
        sop_id: str,
        sop_title: str,
        status: str,
        steps_completed: int,
        total_steps: int,
        notes: str,
    ) -> str:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO troubleshooting_tickets (
                    ticket_code, call_id, sop_id, sop_title, status,
                    steps_completed, total_steps, notes, created_at
                ) VALUES ('', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (call_id, sop_id, sop_title, status, steps_completed, total_steps, notes, now),
            )
            row_id = cur.lastrowid
            code = f"TKT-{row_id:04d}"
            await db.execute(
                "UPDATE troubleshooting_tickets SET ticket_code = ? WHERE id = ?",
                (code, row_id),
            )
            await db.commit()
        return code

    async def create_suggestion(
        self,
        *,
        call_id: str,
        language: str,
        category: str,
        summary: str,
        details: str,
        priority: str = "normal",
        webhook_status: str = "skipped",
    ) -> str:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO suggestions (
                    suggestion_code, call_id, language, category, summary,
                    details, priority, webhook_status, created_at
                ) VALUES ('', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (call_id, language, category, summary, details, priority, webhook_status, now),
            )
            row_id = cur.lastrowid
            code = f"SUG-{row_id:04d}"
            await db.execute(
                "UPDATE suggestions SET suggestion_code = ? WHERE id = ?",
                (code, row_id),
            )
            await db.commit()
        return code

    async def update_suggestion_webhook_status(self, suggestion_code: str, status: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE suggestions SET webhook_status = ? WHERE suggestion_code = ?",
                (status, suggestion_code),
            )
            await db.commit()

    async def create_handoff(
        self,
        *,
        call_id: str,
        mode: str,
        target_extension: str,
        reason: str,
        summary: str,
        steps_tried: list[dict[str, Any]],
        status: str,
    ) -> str:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO handoffs (
                    handoff_code, call_id, mode, target_extension, reason,
                    summary, steps_tried_json, status, created_at
                ) VALUES ('', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    call_id,
                    mode,
                    target_extension,
                    reason,
                    summary,
                    json.dumps(steps_tried, ensure_ascii=False),
                    status,
                    now,
                ),
            )
            row_id = cur.lastrowid
            code = f"HND-{row_id:04d}"
            await db.execute(
                "UPDATE handoffs SET handoff_code = ? WHERE id = ?",
                (code, row_id),
            )
            await db.commit()
        return code

    async def list_calls(self, limit: int = 50) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM calls ORDER BY started_at DESC LIMIT ?",
                (limit,),
            )
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_call(self, call_id: str) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM calls WHERE call_id = ?", (call_id,))
            row = await cur.fetchone()
            if row is None:
                return None
            ev_cur = await db.execute(
                "SELECT event_type, payload_json, created_at FROM call_events "
                "WHERE call_id = ? ORDER BY id ASC",
                (call_id,),
            )
            events = [
                {
                    "event_type": e["event_type"],
                    "payload": json.loads(e["payload_json"]),
                    "created_at": e["created_at"],
                }
                for e in await ev_cur.fetchall()
            ]
        return {**dict(row), "events": events}

    async def list_suggestions(self, limit: int = 100) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM suggestions ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def list_tickets(self, limit: int = 100) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM troubleshooting_tickets ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def list_handoffs(self, limit: int = 100) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM handoffs ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            rows = await cur.fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["steps_tried"] = json.loads(item.pop("steps_tried_json", "[]"))
            out.append(item)
        return out
