"""Tests for FastAPI backend endpoints, LiveKit token minting, and SQLite persistence."""

from __future__ import annotations

from pathlib import Path

import pytest
from agent.config import AppSettings
from agent.sop_engine import SopEngine
from backend import app as backend_app_module
from backend.db import SupportDatabase
from fastapi.testclient import TestClient


@pytest.fixture()
def backend_client(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "test_support.db"
    settings = AppSettings(
        database_path=db_path,
        sops_dir=Path(__file__).resolve().parents[1] / "data" / "sops",
        faqs_path=Path(__file__).resolve().parents[1] / "data" / "faqs.yaml",
        livekit_api_key="devkey",
        livekit_api_secret="secret",
        livekit_url="ws://127.0.0.1:7880",
    )
    db = SupportDatabase(db_path)
    sop_engine = SopEngine(settings.sops_dir, settings.faqs_path)

    monkeypatch.setattr(backend_app_module, "_db", db)
    monkeypatch.setattr(backend_app_module, "_sop_engine", sop_engine)
    backend_app_module.app.dependency_overrides[backend_app_module.get_app_settings] = lambda: (
        settings
    )
    try:
        with TestClient(backend_app_module.app) as client:
            yield client, db
    finally:
        backend_app_module.app.dependency_overrides.clear()


def test_token_endpoint_mints_jwt_and_persists_call(backend_client):
    client, _db = backend_client
    resp = client.post("/api/token", json={"caller_name": "Karim", "language_hint": "ar"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token"]
    assert body["room_name"].startswith("test-call-")
    assert body["call_id"].startswith("CALL-")

    calls = client.get("/api/calls").json()["items"]
    assert any(c["call_id"] == body["call_id"] for c in calls)


def test_sops_and_faqs_endpoints(backend_client):
    client, _db = backend_client
    sops = client.get("/api/sops").json()["items"]
    assert len(sops) == 3
    assert {s["id"] for s in sops} == {
        "login_issues",
        "internet_connectivity",
        "billing_and_payment",
    }
    faqs = client.get("/api/faqs").json()["items"]
    assert len(faqs) >= 5


@pytest.mark.asyncio
async def test_suggestions_tickets_handoffs_endpoints(backend_client):
    client, db = backend_client
    call_id = await db.upsert_call(room_name="r1", caller_identity="u1")
    sug_code = await db.create_suggestion(
        call_id=call_id,
        language="ar",
        category="payments",
        summary="إضافة الدفع عبر InstaPay",
        details="عندي اقتراح تضيفوا الدفع بـ InstaPay",
        webhook_status="skipped",
    )
    tkt_code = await db.create_ticket(
        call_id=call_id,
        sop_id="login_issues",
        sop_title="App Login & Freeze Issues",
        status="resolved",
        steps_completed=2,
        total_steps=3,
        notes="Resolved on Step 2",
    )
    hnd_code = await db.create_handoff(
        call_id=call_id,
        mode="simulated",
        target_extension="sip:100@192.168.1.10",
        reason="Caller asked for human",
        summary="Wanted Tier-2 support",
        steps_tried=[{"step_number": 1, "resolved": False}],
        status="simulated",
    )

    assert sug_code == "SUG-0001"
    assert tkt_code == "TKT-0001"
    assert hnd_code == "HND-0001"

    assert len(client.get("/api/suggestions").json()["items"]) == 1
    assert len(client.get("/api/tickets").json()["items"]) == 1
    assert len(client.get("/api/handoffs").json()["items"]) == 1


def test_spa_routes_and_unknown_api_404(backend_client):
    client, _db = backend_client
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "text/html" in root_resp.headers.get("content-type", "")

    spa_resp = client.get("/calls")
    assert spa_resp.status_code == 200
    assert "text/html" in spa_resp.headers.get("content-type", "")

    api_404 = client.get("/api/nonexistent")
    assert api_404.status_code == 404


def test_internal_events_persist_flag(backend_client):
    client, _db = backend_client
    tok = client.post("/api/token", json={"caller_name": "EventTest"}).json()
    cid = tok["call_id"]

    r1 = client.post(
        "/api/internal/events",
        json={
            "call_id": cid,
            "event_type": "transcript.entry",
            "payload": {"text": "persisted"},
            "persist": True,
        },
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/api/internal/events",
        json={
            "call_id": cid,
            "event_type": "transcript.entry",
            "payload": {"text": "ws-only"},
            "persist": False,
        },
    )
    assert r2.status_code == 200

    detail = client.get(f"/api/calls/{cid}").json()
    assert len(detail["events"]) == 1
    assert detail["events"][0]["payload"]["text"] == "persisted"
