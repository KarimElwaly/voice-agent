"""LiveKit Agents worker entry point for the Bilingual Support Voice Agent."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import os
import uuid

# Bound BLAS thread pools on Windows so LiveKit worker threads never exhaust commit memory
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

from backend.db import SupportDatabase
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    JobContext,
    JobProcess,
    MetricsCollectedEvent,
    UserInputTranscribedEvent,
    cli,
)
from livekit.agents.metrics import EOUMetrics, LLMMetrics, TTSMetrics

from agent.config import get_app_settings
from agent.prompts import GREETING_INSTRUCTION
from agent.sop_engine import SopEngine
from agent.state import CallSessionState
from agent.tools import SupportAgent, SupportLogic
from agent.voicegw_client import (
    build_llm,
    build_stt,
    build_tts,
    build_vad,
    check_voicegw_health,
)

load_dotenv()
log = logging.getLogger("support-agent")

_settings = get_app_settings()


def prewarm(proc: JobProcess) -> None:
    """Pre-load Silero VAD and warm lazy OpenAI modules once per worker process."""
    for mod in ("openai.lib.streaming.chat._events", "openai.resources.audio.transcriptions"):
        with contextlib.suppress(Exception):
            importlib.import_module(mod)
    proc.userdata["vad"] = build_vad()
    try:
        proc.userdata["voicegw_health"] = check_voicegw_health(_settings)
    except Exception as exc:
        # Log clearly with remediation hint; entrypoint re-checks per call
        log.warning("Prewarm voicegw check warning: %s", exc)


server = AgentServer(
    setup_fnc=prewarm,
    ws_url=_settings.livekit_url,
    api_key=_settings.livekit_api_key,
    api_secret=_settings.livekit_api_secret,
    num_idle_processes=1,
    initialize_process_timeout=60.0,
)


def _derive_call_id(room_name: str) -> str:
    if room_name.startswith("test-call-"):
        return f"CALL-{room_name.removeprefix('test-call-').upper()}"
    if room_name.startswith("call-"):
        return f"CALL-{room_name.removeprefix('call-').upper()}"
    return f"CALL-{uuid.uuid4().hex[:8].upper()}"


def _extract_caller(room: rtc.Room) -> tuple[bool, str, str]:
    """Return (is_sip_call, caller_identity, participant_identity)."""
    for participant in room.remote_participants.values():
        if participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
            return True, participant.identity, participant.identity
    for participant in room.remote_participants.values():
        return False, participant.identity, participant.identity
    return False, "unknown-caller", ""


def _log_latency_metrics(call_id: str, event: MetricsCollectedEvent) -> None:
    metrics = event.metrics
    if isinstance(metrics, LLMMetrics):
        log.info(
            "[%s] LLM timing: total=%.0fms first_token=%.0fms tokens=%d speed=%.1f tokens/s "
            "speech_id=%s",
            call_id,
            metrics.duration * 1000,
            metrics.ttft * 1000,
            metrics.completion_tokens,
            metrics.tokens_per_second,
            metrics.speech_id or "-",
        )
    elif isinstance(metrics, TTSMetrics):
        log.info(
            "[%s] TTS timing: total=%.0fms first_audio=%.0fms audio=%.0fms chars=%d "
            "speech_id=%s",
            call_id,
            metrics.duration * 1000,
            metrics.ttfb * 1000,
            metrics.audio_duration * 1000,
            metrics.characters_count,
            metrics.speech_id or "-",
        )
    elif isinstance(metrics, EOUMetrics):
        log.info(
            "[%s] Turn timing: end_of_utterance=%.0fms transcription=%.0fms "
            "turn_callback=%.0fms speech_id=%s",
            call_id,
            metrics.end_of_utterance_delay * 1000,
            metrics.transcription_delay * 1000,
            metrics.on_user_turn_completed_delay * 1000,
            metrics.speech_id or "-",
        )


@server.rtc_session(agent_name=_settings.agent_name)
async def entrypoint(ctx: JobContext) -> None:
    settings = get_app_settings()
    await asyncio.to_thread(check_voicegw_health, settings)

    await ctx.connect()
    is_sip, caller_identity, participant_identity = _extract_caller(ctx.room)
    call_id = _derive_call_id(ctx.room.name)

    db = SupportDatabase(settings.database_path)
    sop_engine = SopEngine(settings.sops_dir, settings.faqs_path)
    state = CallSessionState(
        call_id=call_id,
        room_name=ctx.room.name,
        caller_identity=caller_identity,
        is_sip_call=is_sip,
        participant_identity=participant_identity,
        db=db,
        room=ctx.room,
        backend_url=settings.backend_url,
    )
    await state.initialize_db()

    @ctx.room.on("participant_connected")
    def _on_participant_connected(participant: rtc.RemoteParticipant) -> None:
        if participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
            state.is_sip_call = True
        if not state.participant_identity:
            state.caller_identity = participant.identity
            state.participant_identity = participant.identity
            asyncio.create_task(state.sync_call_row())

    vad = ctx.proc.userdata.get("vad") or build_vad()
    stt = build_stt(settings, vad)
    tts = build_tts(settings)
    llm = build_llm(settings)

    logic = SupportLogic(state=state, sop_engine=sop_engine, settings=settings)
    agent = SupportAgent(logic=logic)

    session = AgentSession(
        vad=vad,
        stt=stt,
        llm=llm,
        tts=tts,
        allow_interruptions=True,
        min_endpointing_delay=0.6,
        max_endpointing_delay=2,
    )

    @session.on("user_input_transcribed")
    def _on_user_transcribed(event: UserInputTranscribedEvent) -> None:
        if event.is_final and event.transcript.strip():
            if event.language and state.detected_language == "unknown":
                state.detected_language = event.language
            asyncio.create_task(state.record_transcript("user", event.transcript))

    @session.on("conversation_item_added")
    def _on_conversation_item(event: ConversationItemAddedEvent) -> None:
        item = event.item
        role = getattr(item, "role", None)
        text = getattr(item, "text_content", "") or ""
        if role == "assistant" and text.strip():
            asyncio.create_task(state.record_transcript("agent", text))

    @session.on("metrics_collected")
    def _on_metrics_collected(event: MetricsCollectedEvent) -> None:
        _log_latency_metrics(call_id, event)

    try:
        await session.start(agent=agent, room=ctx.room)
        await state.emit_event("state.updated", {"status": "connected"})
        await session.generate_reply(instructions=GREETING_INSTRUCTION)

        disconnect_event = asyncio.Event()

        @ctx.room.on("disconnected")
        def _on_disconnected(*_args) -> None:
            disconnect_event.set()

        @session.on("close")
        def _on_session_closed(*_args) -> None:
            disconnect_event.set()

        await disconnect_event.wait()
    finally:
        await state.close()
        with contextlib.suppress(Exception):
            await ctx.room.disconnect()


if __name__ == "__main__":
    cli.run_app(server)
