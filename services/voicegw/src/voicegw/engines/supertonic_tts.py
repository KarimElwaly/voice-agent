"""Supertonic 3 TTS (ONNX, ~99M params, 31 languages incl. Arabic, OpenRAIL-M).

Fixed preset voices (F1-F5, M1-M5), so the voice does not drift between
sentences. Runs fast on CPU; ``pip install supertonic``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator

import numpy as np

from ..common.protocols import SAMPLE_RATE_OUT, AudioChunk, EngineInfo, Voice
from ..common.text_chunker import chunk_text, extract_speed_tags, parse_pause_ms

log = logging.getLogger(__name__)

MODEL_ID = "Supertone/supertonic-3"
VOICE_PREFIX = "st_"
DEFAULT_STYLE = "F1"
TOTAL_STEPS = 8


def style_name(voice: Voice) -> str:
    if voice.id.startswith(VOICE_PREFIX):
        return voice.id[len(VOICE_PREFIX) :].upper()
    return DEFAULT_STYLE


def language_code(voice: Voice) -> str:
    return (voice.language or "ar").split("-")[0].lower()


class SupertonicTts:
    def __init__(self) -> None:
        self._tts = None
        self._styles: dict[str, object] = {}
        self.info = EngineInfo(
            engine_id="supertonic",
            model_id=MODEL_ID,
            device="cpu",
            dtype="onnx",
            rtf_estimate=0.1,
            realtime_capable=True,
            notes="Fixed preset voices, 31 languages, runs on CPU. OpenRAIL-M license.",
            allocator="none",
        )

    def load(self) -> None:
        if self._tts is not None:
            return
        from supertonic import TTS

        t0 = time.perf_counter()
        self._tts = TTS(auto_download=True)
        log.info("Loaded %s in %.1fs", MODEL_ID, time.perf_counter() - t0)

    def unload(self) -> None:
        self._tts = None
        self._styles.clear()

    def supports(self, voice: Voice) -> bool:
        return (voice.id.startswith(VOICE_PREFIX) or voice.id == "default") and not voice.is_clone

    def _style(self, name: str):
        if name not in self._styles:
            self._styles[name] = self._tts.get_voice_style(voice_name=name)
        return self._styles[name]

    def _generate(self, text: str, voice: Voice) -> np.ndarray:
        wav, _ = self._tts.synthesize(
            text,
            voice_style=self._style(style_name(voice)),
            total_steps=TOTAL_STEPS,
            lang=language_code(voice),
        )
        samples = np.asarray(wav, dtype=np.float32).reshape(-1)
        rate = int(self._tts.sample_rate)
        if rate != SAMPLE_RATE_OUT and len(samples):
            import librosa

            samples = librosa.resample(samples, orig_sr=rate, target_sr=SAMPLE_RATE_OUT)
        return samples.astype(np.float32)

    def synthesize(self, text: str, voice: Voice, urgent: bool = False) -> Iterator[AudioChunk]:
        if not self.supports(voice):
            raise ValueError(f"supertonic does not support voice {voice.id!r}")
        self.load()
        pieces = chunk_text(text)
        if not pieces:
            yield AudioChunk(np.zeros(0, dtype=np.float32), SAMPLE_RATE_OUT, is_final=True)
            return

        for i, piece in enumerate(pieces):
            is_final = i == len(pieces) - 1
            pause_ms = parse_pause_ms(piece)
            if pause_ms is not None:
                samples = np.zeros(int(SAMPLE_RATE_OUT * pause_ms / 1000.0), dtype=np.float32)
                yield AudioChunk(samples, SAMPLE_RATE_OUT, is_final=is_final)
                continue
            clean_piece, _speed = extract_speed_tags(piece)
            if not clean_piece:
                continue
            yield AudioChunk(self._generate(clean_piece, voice), SAMPLE_RATE_OUT, is_final=is_final)


def build_cpu() -> SupertonicTts:
    return SupertonicTts()
