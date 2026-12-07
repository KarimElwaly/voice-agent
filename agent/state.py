"""Per-call session state, LiveKit Data Channel publishing, and backend event sync."""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from backend.db import SupportDatabase

log = logging.getLogger(__name__)
_SSL_CONTEXT = ssl.create_default_context()


def _ts() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


@dataclass
class CallSessionState:
    call_id: str
    room_name: str
    caller_identity: str
    is_sip_call: bool = False
    participant_identity: str = ""
    detected_language: str = "unknown"
    intent: str = "pending"
    summary: str = ""
    active_sop_id: str | None = None
    active_sop_title: str = ""
    current_step_index: int = 0
    total_steps: int = 0
    completed_steps: list[dict[str, Any]] = field(default_factory=list)
    transcript_log: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    handoff_triggered: bool = False
    status: str = "active"

    # Runtime collaborators (not serialized)
    db: SupportDatabase | None = None
    room: Any = None
    backend_url: str = ""
    _http: httpx.AsyncClient | None = None
    _pending_posts: set[asyncio.Task[None]] = field(default_factory=set)

    def snapshot(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "room_name": self.room_name,
            "caller_identity": self.caller_identity,
            "is_sip_call": self.is_sip_call,
            "detected_language": self.detected_language,
            "intent": self.intent,
            "summary": self.summary,
            "active_sop_id": self.active_sop_id,
            "active_sop_title": self.active_sop_title,
            "current_step_index": self.current_step_index,
            "total_steps": self.total_steps,
            "completed_steps": list(self.completed_steps),
            "handoff_triggered": self.handoff_triggered,
        }

    async def initialize_db(self) -> None:
        if self.db is not None:
            await self.db.initialize()
            await self.db.upsert_call(
                call_id=self.call_id,
                room_name=self.room_name,
                caller_identity=self.caller_identity,
                is_sip_call=self.is_sip_call,
                detected_language=self.detected_language,
                intent=self.intent,
                status="active",
            )

    async def sync_call_row(self, *, status: str | None = None, ended: bool = False) -> None:
        if status is not None:
            self.status = status
        if self.db is not None:
            await self.db.upsert_call(
                call_id=self.call_id,
                room_name=self.room_name,
                caller_identity=self.caller_identity,
                is_sip_call=self.is_sip_call,
                detected_language=self.detected_language,
                intent=self.intent,
                active_sop_id=self.active_sop_id,
                current_step=self.current_step_index,
                status=status,
                summary=self.summary,
                ended=ended,
            )

    async def emit_event(self, event_type: str, payload: dict[str, Any]) -> None:
        envelope = {
            "call_id": self.call_id,
            "room_name": self.room_name,
            "event_type": event_type,
            "payload": payload,
            "state": self.snapshot(),
            "ts": _ts(),
        }

        if self.db is not None:
            try:
                await self.db.append_event(self.call_id, event_type, payload)
            except Exception as exc:
                log.debug("DB append_event skipped: %s", exc)

        # Publish over LiveKit Data Channel to connected WebRTC test UI
        if self.room is not None and getattr(self.room, "local_participant", None) is not None:
            try:
                data = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
                await self.room.local_participant.publish_data(
                    data, reliable=True, topic="support.state"
                )
            except Exception as exc:
                log.debug("Data channel publish skipped: %s", exc)

        # Also forward to FastAPI WebSocket bus if backend_url is configured
        if self.backend_url:
            task = asyncio.create_task(self._post_backend_event(event_type, payload))
            self._pending_posts.add(task)
            task.add_done_callback(self._pending_posts.discard)

    async def _post_backend_event(self, event_type: str, payload: dict[str, Any]) -> None:
        try:
            if self._http is None:
                self._http = httpx.AsyncClient(
                    base_url=self.backend_url, verify=_SSL_CONTEXT, timeout=2.0
                )
            await self._http.post(
                "/api/internal/events",
                json={
                    "call_id": self.call_id,
                    "room_name": self.room_name,
                    "event_type": event_type,
                    "payload": {**payload, "state": self.snapshot()},
                    "persist": self.db is None,
                },
            )
        except Exception:
            # Non-fatal: Data Channel and SQLite already hold the canonical event
            pass

    async def record_transcript(self, role: str, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        entry = {"role": role, "text": clean, "ts": _ts()}
        self.transcript_log.append(entry)
        await self.emit_event("transcript.entry", entry)

    async def record_tool_call(self, tool: str, latency_ms: float, summary: str) -> None:
        entry = {
            "tool": tool,
            "latency_ms": round(latency_ms, 1),
            "summary": summary,
            "ts": _ts(),
        }
        self.tool_calls.append(entry)
        await self.emit_event("tool.call", entry)

    async def close(self) -> None:
        terminal_status = (
            self.status
            if self.status
            in {
                "resolved",
                "escalated",
                "handoff_simulated",
                "handoff_initiated",
                "handoff_failed",
            }
            else "ended"
        )
        await self.sync_call_row(status=terminal_status, ended=True)
        if self._pending_posts:
            await asyncio.gather(*list(self._pending_posts), return_exceptions=True)
        if self._http is not None:
            await self._http.aclose()
            self._http = None
