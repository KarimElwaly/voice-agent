"""FastAPI admin, token issuer, WebSocket event bus, and static Web Test UI."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from agent.config import AppSettings, get_app_settings
from agent.sop_engine import SopEngine
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from livekit import api as lk_api

from backend.db import SupportDatabase
from backend.schemas import CallEventIngest, TokenRequest, TokenResponse

log = logging.getLogger(__name__)


class ConnectionManager:
    """Broadcasts live agent events to connected inspector browser tabs."""

    def __init__(self) -> None:
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.active):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active.discard(ws)


_ws_manager = ConnectionManager()
_db: SupportDatabase | None = None
_sop_engine: SopEngine | None = None


def get_db(settings: AppSettings = Depends(get_app_settings)) -> SupportDatabase:
    global _db
    if _db is None:
        _db = SupportDatabase(settings.database_path)
    return _db


def get_sop_engine(settings: AppSettings = Depends(get_app_settings)) -> SopEngine:
    global _sop_engine
    if _sop_engine is None:
        _sop_engine = SopEngine(settings.sops_dir, settings.faqs_path)
    return _sop_engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_app_settings()
    db = get_db(settings)
    await db.initialize()
    get_sop_engine(settings)
    yield


app = FastAPI(
    title="Bilingual Customer Support Voice Agent API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8080",
        "http://localhost:8080",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _mint_livekit_token(
    settings: AppSettings,
    *,
    room_name: str,
    identity: str,
    name: str,
) -> str:
    token = (
        lk_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(name)
        .with_grants(
            lk_api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .with_room_config(
            lk_api.RoomConfiguration(
                agents=[lk_api.RoomAgentDispatch(agent_name=settings.agent_name)]
            )
        )
    )
    return token.to_jwt()


@app.post("/api/token", response_model=TokenResponse)
async def create_token(
    req: TokenRequest,
    settings: AppSettings = Depends(get_app_settings),
    db: SupportDatabase = Depends(get_db),
) -> TokenResponse:
    short_id = uuid.uuid4().hex[:8]
    room_name = f"test-call-{short_id}"
    identity = f"web-{short_id}"
    call_id = f"CALL-{short_id.upper()}"
    jwt = _mint_livekit_token(
        settings,
        room_name=room_name,
        identity=identity,
        name=req.caller_name,
    )
    await db.upsert_call(
        call_id=call_id,
        room_name=room_name,
        caller_identity=identity,
        is_sip_call=False,
        detected_language=req.language_hint or "unknown",
        status="token_issued",
    )
    return TokenResponse(
        token=jwt,
        url=settings.livekit_url,
        room_name=room_name,
        identity=identity,
        call_id=call_id,
    )


async def _probe_http(url: str, timeout: float = 2.0) -> tuple[bool, int | None, Any]:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url)
            try:
                body = resp.json()
            except Exception:
                body = resp.text[:200]
            return resp.status_code < 500, resp.status_code, body
    except Exception as exc:
        return False, None, str(exc)


@app.get("/api/health")
async def health(
    settings: AppSettings = Depends(get_app_settings),
    db: SupportDatabase = Depends(get_db),
    sops: SopEngine = Depends(get_sop_engine),
) -> dict[str, Any]:
    await db.initialize()
    llm_models_url = f"{settings.llm_base_url.rstrip('/')}/models"
    (
        (vgw_ok, vgw_code, vgw_body),
        (llm_ok, llm_code, llm_body),
        (lk_ok, lk_code, _),
    ) = await asyncio.gather(
        _probe_http(settings.voicegw_health_url, timeout=1.5),
        _probe_http(llm_models_url, timeout=1.5),
        _probe_http(settings.livekit_http_url, timeout=1.5),
    )

    return {
        "status": "ok",
        "database": str(settings.database_path),
        "sops_loaded": len(sops.sops),
        "faqs_loaded": len(sops.faqs),
        "voicegw": {
            "reachable": vgw_ok,
            "status_code": vgw_code,
            "detail": vgw_body,
        },
        "llm": {
            "reachable": llm_ok,
            "status_code": llm_code,
            "model": settings.llm_model,
            "base_url": settings.llm_base_url,
            "detail": llm_body if not llm_ok else "ok",
        },
        "livekit": {
            "reachable": lk_ok,
            "status_code": lk_code,
            "url": settings.livekit_url,
        },
    }


@app.get("/api/calls")
async def list_calls(db: SupportDatabase = Depends(get_db)) -> dict[str, Any]:
    return {"items": await db.list_calls()}


@app.get("/api/calls/{call_id}")
async def get_call(call_id: str, db: SupportDatabase = Depends(get_db)) -> dict[str, Any]:
    row = await db.get_call(call_id)
    if row is None:
        raise HTTPException(404, f"Call {call_id!r} not found")
    return row


@app.get("/api/suggestions")
async def list_suggestions(db: SupportDatabase = Depends(get_db)) -> dict[str, Any]:
    return {"items": await db.list_suggestions()}


@app.get("/api/tickets")
async def list_tickets(db: SupportDatabase = Depends(get_db)) -> dict[str, Any]:
    return {"items": await db.list_tickets()}


@app.get("/api/handoffs")
async def list_handoffs(db: SupportDatabase = Depends(get_db)) -> dict[str, Any]:
    return {"items": await db.list_handoffs()}


@app.get("/api/sops")
async def list_sops(sops: SopEngine = Depends(get_sop_engine)) -> dict[str, Any]:
    return {"items": sops.list_sops()}


@app.get("/api/faqs")
async def list_faqs(sops: SopEngine = Depends(get_sop_engine)) -> dict[str, Any]:
    return {"items": sops.list_faqs()}


@app.post("/api/internal/events")
async def ingest_event(
    event: CallEventIngest,
    db: SupportDatabase = Depends(get_db),
) -> dict[str, str]:
    if event.persist:
        await db.append_event(event.call_id, event.event_type, event.payload)
    await _ws_manager.broadcast(
        {
            "call_id": event.call_id,
            "room_name": event.room_name,
            "event_type": event.event_type,
            "payload": event.payload,
        }
    )
    return {"status": "accepted"}


@app.websocket("/ws/events")
async def events_ws(ws: WebSocket) -> None:
    await _ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        with contextlib.suppress(Exception):
            _ws_manager.disconnect(ws)


_WEB_DIR = Path(__file__).resolve().parents[1] / "web"
_DIST_DIR = _WEB_DIR / "dist"


def _serve_spa_or_file(rel_path: str = ""):
    if not _DIST_DIR.is_dir():
        return {"status": "backend running", "ui": "web/dist not built yet"}

    dist_root = _DIST_DIR.resolve()
    if rel_path:
        candidate = (dist_root / rel_path).resolve()
        if candidate.is_relative_to(dist_root) and candidate.is_file():
            return FileResponse(candidate)

    index_file = dist_root / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {"status": "backend running", "ui": "web/dist/index.html not built yet"}


@app.get("/", include_in_schema=False)
async def index():
    return _serve_spa_or_file()


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    normalized = full_path.lstrip("/")
    if normalized == "api" or normalized.startswith(("api/", "ws/")):
        raise HTTPException(404, "Not found")
    return _serve_spa_or_file(normalized)
