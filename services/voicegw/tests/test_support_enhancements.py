"""Tests for support-agent adaptations inside vendored services/voicegw."""

from __future__ import annotations

import contextlib
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from voicegw.common.config import Profile, ProfileResolution, Settings
from voicegw.common.errors import EngineUnavailable
from voicegw.common.lexicon import LexiconManager
from voicegw.common.protocols import AudioChunk, EngineInfo, Voice
from voicegw.engines import registry
from voicegw.engines.voices import VoiceRegistry


def test_commercial_tts_registered_and_fails_cleanly_without_url(monkeypatch):
    assert "commercial-tts" in registry.TTS_ENGINES
    monkeypatch.delenv("VOICEGW_COMMERCIAL_TTS_URL", raising=False)
    from voicegw.common.config import get_settings

    get_settings.cache_clear()
    res = ProfileResolution(Profile.CPU, "test", "cpu")
    engine = registry.TTS_ENGINES["commercial-tts"](res)
    with pytest.raises(EngineUnavailable, match="VOICEGW_COMMERCIAL_TTS_URL"):
        engine.load()


def test_support_lexicon_expands_bilingual_terms():
    lex_path = Path(__file__).resolve().parents[1] / "voices" / "lexicon.json"
    mgr = LexiconManager(lex_path)
    out = mgr.apply("جرب تقفل الـ App وتعمل Login على Router عبر Wi-Fi و InstaPay")
    assert "أب" in out
    assert "لوج إن" in out
    assert "راوتر" in out
    assert "واي فاي" in out
    assert "إنستا باي" in out


def test_piper_22050_pcm_stream_is_resampled_to_24000(monkeypatch):
    from voicegw import core as core_module
    from voicegw.api import app as app_module

    class Fake22kTts:
        def __init__(self):
            self.info = EngineInfo("piper", "ar_JO-kareem-medium", "cpu", "int8", 0.05, True)

        def load(self):
            pass

        def unload(self):
            pass

        def supports(self, voice: Voice) -> bool:
            return not voice.is_clone

        def synthesize(self, text, voice, urgent=False):
            # 1 second at 22,050 Hz -> resampled to 24,000 Hz = 48,000 bytes PCM16
            yield AudioChunk(np.zeros(22050, dtype=np.float32), 22050, is_final=True)

    instance = core_module.VoiceCore(Settings(profile=Profile.CPU))
    instance.resolution = ProfileResolution(Profile.CPU, "test", "cpu")
    instance.tts = Fake22kTts()
    instance.voices = VoiceRegistry(Path(__file__).resolve().parents[1] / "voices")
    instance._ready = True
    monkeypatch.setattr(core_module, "_core", instance)

    @contextlib.asynccontextmanager
    async def _noop(_app):
        yield

    monkeypatch.setattr(app_module.app.router, "lifespan_context", _noop)
    with TestClient(app_module.app) as client:
        resp = client.post(
            "/v1/audio/speech",
            json={"input": "مرحبا", "voice": "default", "response_format": "pcm"},
        )
    assert resp.status_code == 200
    # 24,000 samples * 2 bytes = 48,000 bytes (allowing slight librosa filter edge tolerance)
    assert abs(len(resp.content) - 48000) <= 64
