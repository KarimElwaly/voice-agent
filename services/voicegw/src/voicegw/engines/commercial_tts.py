"""Commercial-safe external TTS adapter stub.

OmniVoice weights are CC-BY-NC (non-commercial). Before deploying commercially,
set ``VOICEGW_TTS_ENGINE=commercial-tts`` and point ``VOICEGW_COMMERCIAL_TTS_URL``
at an OpenAI-compatible commercial TTS endpoint (e.g., ElevenLabs / Azure /
OpenAI / Cartesia / Google Cloud TTS proxy), or use ``VOICEGW_TTS_ENGINE=piper``.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import httpx
import numpy as np

from ..common.config import get_settings
from ..common.errors import EngineUnavailable
from ..common.protocols import SAMPLE_RATE_OUT, AudioChunk, EngineInfo, Voice

log = logging.getLogger(__name__)


class CommercialTtsAdapter:
    """Forwards synthesis to an OpenAI-compatible commercial TTS endpoint."""

    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = (settings.commercial_tts_url or "").rstrip("/")
        self.api_key = settings.commercial_tts_api_key or ""
        self.model = settings.commercial_tts_model
        self.default_voice = settings.commercial_tts_voice
        self._client: httpx.Client | None = None
        self.info = EngineInfo(
            engine_id="commercial-tts",
            model_id=self.model,
            device="remote",
            dtype="pcm16",
            rtf_estimate=0.1,
            realtime_capable=True,
            allocator="none",
            notes="Commercial-safe multilingual TTS adapter (external OpenAI-compatible endpoint).",
        )

    def load(self) -> None:
        if not self.base_url:
            raise EngineUnavailable(
                "commercial-tts",
                "VOICEGW_COMMERCIAL_TTS_URL is not configured.",
                "Set VOICEGW_COMMERCIAL_TTS_URL and VOICEGW_COMMERCIAL_TTS_API_KEY in .env, "
                "or switch VOICEGW_TTS_ENGINE=piper / omnivoice for local dev.",
            )
        if self._client is None:
            headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
            self._client = httpx.Client(base_url=self.base_url, headers=headers, timeout=30.0)

    def unload(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def supports(self, voice: Voice) -> bool:
        return not voice.is_clone

    def synthesize(self, text: str, voice: Voice, urgent: bool = False) -> Iterator[AudioChunk]:
        self.load()
        assert self._client is not None
        payload = {
            "model": self.model,
            "input": text,
            "voice": self.default_voice if voice.id == "default" else voice.id,
            "response_format": "pcm",
        }
        with self._client.stream("POST", "/audio/speech", json=payload) as resp:
            resp.raise_for_status()
            buf = bytearray()
            chunk_bytes = SAMPLE_RATE_OUT * 2 // 5  # ~200 ms per chunk
            for piece in resp.iter_bytes():
                buf.extend(piece)
                # Keep sample-aligned (2 bytes per int16 sample)
                usable = (len(buf) // 2) * 2
                if usable >= chunk_bytes:
                    raw = bytes(buf[:usable])
                    del buf[:usable]
                    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                    yield AudioChunk(samples=samples, sample_rate=SAMPLE_RATE_OUT, is_final=False)
            usable = (len(buf) // 2) * 2
            if usable > 0:
                samples = (
                    np.frombuffer(bytes(buf[:usable]), dtype="<i2").astype(np.float32) / 32768.0
                )
                yield AudioChunk(samples=samples, sample_rate=SAMPLE_RATE_OUT, is_final=True)
            else:
                yield AudioChunk(
                    samples=np.zeros(0, dtype=np.float32),
                    sample_rate=SAMPLE_RATE_OUT,
                    is_final=True,
                )


def build_adapter() -> CommercialTtsAdapter:
    return CommercialTtsAdapter()
