"""Unit tests for agent tools, intent routing, step-by-step SOP flow, and suggestions."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from agent.config import AppSettings
from agent.sop_engine import SopEngine
from agent.state import CallSessionState
from agent.tools import SupportLogic
from backend.db import SupportDatabase

SOPS_DIR = Path(__file__).resolve().parents[1] / "data" / "sops"
FAQS_PATH = Path(__file__).resolve().parents[1] / "data" / "faqs.yaml"


class FakeRoomParticipant:
    def __init__(self) -> None:
        self.published: list[bytes] = []

    async def publish_data(self, data: bytes, reliable: bool = True, topic: str = "") -> None:
        self.published.append(data)


class FakeRoom:
    def __init__(self) -> None:
        self.local_participant = FakeRoomParticipant()


async def _make_logic(
    tmp_path: Path,
    *,
    is_sip_call: bool = False,
    webhook_url: str = "",
    sip_fn=None,
):
    db = SupportDatabase(tmp_path / "support.db")
    await db.initialize()
    room = FakeRoom()
    state = CallSessionState(
        call_id="CALL-TEST01",
        room_name="test-call-01",
        caller_identity="sip_+201000000" if is_sip_call else "web-user-01",
        is_sip_call=is_sip_call,
        participant_identity="sip_+201000000" if is_sip_call else "web-user-01",
        db=db,
        room=room,
    )
    await state.initialize_db()
    sop_engine = SopEngine(SOPS_DIR, FAQS_PATH)
    settings = AppSettings(
        database_path=tmp_path / "support.db",
        suggestion_webhook_url=webhook_url,
        sip_default_transfer_target="sip:100@192.168.1.10",
    )
    logic = SupportLogic(
        state=state,
        sop_engine=sop_engine,
        settings=settings,
        sip_transfer_fn=sip_fn,
    )
    return logic, state, db, room


@pytest.mark.asyncio
async def test_arabic_troubleshooting_resolves_on_step_2(tmp_path: Path):
    logic, state, db, room = await _make_logic(tmp_path)

    res_intent = await logic.classify_intent(
        intent="troubleshooting", language="ar", summary="App login freeze"
    )
    assert res_intent["intent"] == "troubleshooting"

    step1 = await logic.find_troubleshooting_sop(
        issue_description="الـ app بيعمل freeze ومش راضي يعمل login"
    )
    assert step1["found"] is True
    assert step1["sop_id"] == "login_issues"
    assert step1["step_number"] == 1
    assert step1["total_steps"] == 3
    assert "steps" not in step1

    step2 = await logic.advance_sop_step(
        previous_step_resolved=False, caller_feedback="قفلته وفتحته ولسه مهنج"
    )
    assert step2["resolved"] is False
    assert step2["step_number"] == 2
    assert state.current_step_index == 2

    done = await logic.advance_sop_step(
        previous_step_resolved=True, caller_feedback="تمام اشتغل لما غيرت الواي فاي"
    )
    assert done["resolved"] is True
    assert done["ticket_code"] == "TKT-0001"

    tickets = await db.list_tickets()
    assert len(tickets) == 1
    assert tickets[0]["status"] == "resolved"
    assert tickets[0]["steps_completed"] == 2
    assert len(room.local_participant.published) > 0
    assert len(state.tool_calls) == 4


@pytest.mark.asyncio
async def test_suggestion_logged_and_not_treated_as_bug(tmp_path: Path, monkeypatch):
    webhook_payloads: list[dict] = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url: str, json: dict):
            webhook_payloads.append({"url": url, "json": json})
            return httpx.Response(200)

    monkeypatch.setattr("agent.tools.httpx.AsyncClient", FakeAsyncClient)

    logic, state, db, _room = await _make_logic(
        tmp_path, webhook_url="http://127.0.0.1:9999/webhook"
    )
    await logic.classify_intent(
        intent="suggestion", language="ar", summary="Add InstaPay payment option"
    )
    res = await logic.log_suggestion(
        category="payments",
        summary="إضافة الدفع عبر InstaPay",
        original_details="عندي اقتراح تضيفوا الدفع بـ InstaPay",
        priority="normal",
    )
    assert res["logged"] is True
    assert res["suggestion_code"] == "SUG-0001"
    assert res["webhook_status"] == "sent:200"
    assert state.active_sop_id is None
    assert len(webhook_payloads) == 1
    assert len(await db.list_suggestions()) == 1
    assert len(await db.list_tickets()) == 0


@pytest.mark.asyncio
async def test_faq_search_tool(tmp_path: Path):
    logic, _state, db, _room = await _make_logic(tmp_path)
    await logic.classify_intent(
        intent="general_inquiry", language="en", summary="Asked about working hours"
    )
    faq_res = await logic.search_faq(query="What are your working hours?")
    assert faq_res["found"] is True
    assert faq_res["matches"][0]["id"] == "working_hours"
    assert len(await db.list_tickets()) == 0


@pytest.mark.asyncio
async def test_state_close_preserves_terminal_status(tmp_path: Path):
    logic, state, db, _room = await _make_logic(tmp_path)
    await logic.find_troubleshooting_sop(issue_description="internet down")
    await logic.advance_sop_step(previous_step_resolved=True, caller_feedback="fixed")
    await state.close()

    call = await db.get_call("CALL-TEST01")
    assert call is not None
    assert call["status"] == "resolved"
    assert call["ended_at"] is not None

    # Active call with no terminal tool resolution ends as 'ended' with ended_at set
    state2 = CallSessionState(
        call_id="CALL-TEST02",
        room_name="test-call-02",
        caller_identity="web-user-02",
        db=db,
    )
    await state2.initialize_db()
    await state2.close()
    call2 = await db.get_call("CALL-TEST02")
    assert call2 is not None
    assert call2["status"] == "ended"
    assert call2["ended_at"] is not None
