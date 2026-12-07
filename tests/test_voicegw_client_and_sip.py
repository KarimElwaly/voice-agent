"""Tests for voicegw_client builders, health pre-flight, and SIP provisioner validation."""

from __future__ import annotations

import httpx
import pytest
from agent.config import AppSettings
from agent.main import _derive_call_id
from agent.voicegw_client import build_llm, build_stt, build_tts, check_voicegw_health
from scripts.setup_sip import validate_sip_settings


def test_derive_call_id():
    assert _derive_call_id("test-call-ab12cd34") == "CALL-AB12CD34"
    assert _derive_call_id("call-sip99") == "CALL-SIP99"
    assert _derive_call_id("custom-room").startswith("CALL-")


def test_check_voicegw_health_ok(monkeypatch):
    def fake_get(url: str, timeout: float = 5.0):
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "profile": "cpu",
                "residency": "shared",
                "asr_engine": {"engine_id": "faster-whisper"},
                "tts_engine": {"engine_id": "piper"},
            },
        )

    monkeypatch.setattr("agent.voicegw_client.httpx.get", fake_get)
    health = check_voicegw_health(AppSettings())
    assert health["status"] == "ok"


def test_check_voicegw_health_degraded_surfaces_hint(monkeypatch):
    def fake_get(url: str, timeout: float = 5.0):
        return httpx.Response(
            503,
            json={
                "status": "degraded",
                "errors": {
                    "stt": {
                        "engine": "cohere-asr",
                        "reason": "401 gated repo",
                        "hint": "Set HF_TOKEN in .env.",
                    }
                },
            },
        )

    monkeypatch.setattr("agent.voicegw_client.httpx.get", fake_get)
    with pytest.raises(RuntimeError, match="voicegw degraded"):
        check_voicegw_health(AppSettings())


def test_builders_wire_voicegw_and_lm_studio():
    settings = AppSettings(
        voicegw_base_url="http://127.0.0.1:8000/v1",
        voicegw_default_language="auto",
        llm_base_url="http://127.0.0.1:1234/v1",
        llm_model="qwen/qwen3-4b-2507",
        llm_reasoning_effort="none",
    )
    tts = build_tts(settings)
    llm = build_llm(settings)
    assert tts.sample_rate == 24000
    assert llm._opts.extra_body == {"reasoning_effort": "none"}
    assert str(llm._client.base_url).startswith("http://127.0.0.1:1234/v1")

    # Pass a dummy object as VAD to verify STT wiring without loading ONNX in unit test
    stt = build_stt(settings, vad=object())  # type: ignore[arg-type]
    assert stt._opts.detect_language is True


def test_setup_sip_validation(monkeypatch):
    from agent import config as cfg

    cfg.get_app_settings.cache_clear()
    monkeypatch.setenv("SIP_INBOUND_NUMBERS", "")
    monkeypatch.setenv("SIP_ALLOWED_ADDRESSES", "")
    errors, _summary = validate_sip_settings()
    assert any("SIP_INBOUND_NUMBERS" in e for e in errors)

    cfg.get_app_settings.cache_clear()
    monkeypatch.setenv("SIP_INBOUND_NUMBERS", "+201000000000")
    monkeypatch.setenv("SIP_ALLOWED_ADDRESSES", "192.168.1.0/24")
    monkeypatch.setenv("SIP_DEFAULT_TRANSFER_TARGET", "sip:100@192.168.1.10")
    errors2, summary2 = validate_sip_settings()
    assert errors2 == []
    assert summary2["numbers"] == ["+201000000000"]
    cfg.get_app_settings.cache_clear()
