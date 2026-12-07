"""Tests for human escalation: SOP exhaustion, explicit handoff, WebRTC simulation & SIP REFER."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.test_tools_and_routing import _make_logic


@pytest.mark.asyncio
async def test_exhausting_all_sop_steps_triggers_simulated_handoff(tmp_path: Path):
    logic, state, db, room = await _make_logic(tmp_path, is_sip_call=False)

    step1 = await logic.find_troubleshooting_sop(issue_description="internet disconnected")
    assert step1["step_number"] == 1
    step2 = await logic.advance_sop_step(previous_step_resolved=False, caller_feedback="still red")
    assert step2["step_number"] == 2
    step3 = await logic.advance_sop_step(
        previous_step_resolved=False, caller_feedback="still offline"
    )
    assert step3["step_number"] == 3
    exhausted = await logic.advance_sop_step(
        previous_step_resolved=False, caller_feedback="tried another device, still broken"
    )
    assert exhausted["all_steps_exhausted"] is True
    assert exhausted["ticket_code"] == "TKT-0001"

    handoff = await logic.transfer_to_human(
        reason="Unresolved after all 3 internet troubleshooting steps",
        summary="Caller restarted router and verified cable; still offline.",
    )
    assert handoff["transferred"] is True
    assert handoff["mode"] == "simulated"
    assert handoff["handoff_code"] == "HND-0001"

    handoffs = await db.list_handoffs()
    assert len(handoffs) == 1
    assert handoffs[0]["mode"] == "simulated"
    assert len(handoffs[0]["steps_tried"]) == 3

    events = [json.loads(raw.decode("utf-8")) for raw in room.local_participant.published]
    assert any(e["event_type"] == "handoff.simulated" for e in events)


@pytest.mark.asyncio
async def test_explicit_human_handoff_webrtc_simulation(tmp_path: Path):
    logic, state, db, _room = await _make_logic(tmp_path, is_sip_call=False)
    await logic.classify_intent(intent="human_handoff", language="ar", summary="عايز أكلم موظف")
    res = await logic.transfer_to_human(
        reason="Caller explicitly requested human agent",
        summary="Caller asked: عايز أكلم موظف",
    )
    assert res["transferred"] is True
    assert res["mode"] == "simulated"
    assert state.handoff_triggered is True
    assert len(await db.list_handoffs()) == 1


@pytest.mark.asyncio
async def test_sip_participant_executes_real_sip_refer_callback(tmp_path: Path):
    refer_calls: list[tuple[str, str, str]] = []

    async def fake_sip_transfer(room_name: str, identity: str, target: str) -> None:
        refer_calls.append((room_name, identity, target))

    logic, _state, db, room = await _make_logic(
        tmp_path, is_sip_call=True, sip_fn=fake_sip_transfer
    )
    res = await logic.transfer_to_human(
        reason="Outside SOP scope",
        summary="VoIP caller requested billing manager",
        target_extension="sip:205@pbx.local",
    )
    assert res["transferred"] is True
    assert res["mode"] == "sip_refer"
    assert res["status"] == "initiated"
    assert refer_calls == [("test-call-01", "sip_+201000000", "sip:205@pbx.local")]

    handoffs = await db.list_handoffs()
    assert handoffs[0]["mode"] == "sip_refer"
    assert handoffs[0]["target_extension"] == "sip:205@pbx.local"

    events = [json.loads(raw.decode("utf-8")) for raw in room.local_participant.published]
    assert any(e["event_type"] == "handoff.sip" for e in events)
