"""CPU Tiny Voca TTS via an optional local Linux sidecar."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import numpy as np

from ..common.config import get_settings
from ..common.protocols import SAMPLE_RATE_OUT, AudioChunk, EngineInfo, Voice

VOICES = {"default": "arzcs_female", "arzcs_female": "arzcs_female", "arzcs_male": "arzcs_male"}


class TinyVocaTts:
    def __init__(self) -> None:
        self.url = get_settings().tiny_voca_url.rstrip("/")
        self._client: httpx.Client | None = None
        self.info = EngineInfo(
            engine_id="tiny-voca",
            model_id="oddadmix/tiny-voca-neural-egyptian-code-switching",
            device="cpu",
            dtype="float32",
            rtf_estimate=0.1,
            realtime_capable=True,
            allocator="none",
            notes="Egyptian Arabic and English; two fixed voices; requires local sidecar.",
        )

    def load(self) -> None:
        if self._client is not None:
            return
        client = httpx.Client(base_url=self.url, timeout=60.0)
        try:
            response = client.get("/healthz")
            response.raise_for_status()
            if response.json().get("status") != "ok":
                raise RuntimeError("Tiny Voca sidecar is not ready")
        except Exception:
            client.close()
            raise
        self._client = client

    def unload(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def supports(self, voice: Voice) -> bool:
        return not voice.is_clone and voice.id in VOICES

    def synthesize(self, text: str, voice: Voice, urgent: bool = False) -> Iterator[AudioChunk]:
        if not self.supports(voice):
            raise ValueError(f"Tiny Voca does not support voice {voice.id!r}")
        self.load()
        assert self._client is not None
        response = self._client.post("/synthesize", json={"text": text, "voice": VOICES[voice.id]})
        response.raise_for_status()
        if not response.content or len(response.content) % 2:
            raise ValueError("Tiny Voca returned empty or invalid PCM audio")
        samples = np.frombuffer(response.content, dtype="<i2").astype(np.float32) / 32768.0
        yield AudioChunk(samples, SAMPLE_RATE_OUT, is_final=True)


def build_cpu() -> TinyVocaTts:
    return TinyVocaTts()
