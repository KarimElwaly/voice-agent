"""Cohere Transcribe 2 / Transcribe 2 Nano STT engines (Apache-2.0).

Models: ``CohereLabs/cohere-transcribe-2.0`` (2B) and
``CohereLabs/cohere-transcribe-2.0-nano`` (450M). Supported natively by
``transformers`` main (not yet in a release), so install it in the environment
that runs these engines:

    pip install "transformers[torch,audio] @ git+https://github.com/huggingface/transformers"
"""

from __future__ import annotations

import logging
import os
import time

import numpy as np

from ..common.config import get_settings
from ..common.protocols import SAMPLE_RATE_IN, EngineInfo, Transcript
from .vad import chunk_long_audio

log = logging.getLogger(__name__)

MODEL_ID = "CohereLabs/cohere-transcribe-2.0"
NANO_MODEL_ID = "CohereLabs/cohere-transcribe-2.0-nano"
MAX_NEW_TOKENS = 256


class CohereAsr2:
    def __init__(
        self, engine_id: str, model_id: str, device: str, vram_mib: int, rtf_estimate: float
    ) -> None:
        self.model_id = model_id
        self.device = device
        self._model = None
        self._processor = None
        self.info = EngineInfo(
            engine_id=engine_id,
            model_id=model_id,
            device=device,
            dtype="bfloat16",
            rtf_estimate=rtf_estimate,
            realtime_capable=True,
            notes="Cohere Transcribe 2: 14 languages, Apache-2.0. Needs transformers main.",
            vram_mib=vram_mib,
        )

    def load(self) -> None:
        if self._model is not None:
            return
        # Hub kernels (Liger etc.) need triton, which has no Windows build.
        os.environ.setdefault("USE_HUB_KERNELS", "NO")
        import torch
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

        settings = get_settings()
        token = settings.hf_token or os.environ.get("HF_TOKEN")
        t0 = time.perf_counter()
        self._processor = AutoProcessor.from_pretrained(
            self.model_id, token=token, local_files_only=settings.offline
        )
        self._model = AutoModelForSpeechSeq2Seq.from_pretrained(
            self.model_id,
            dtype=torch.bfloat16,
            device_map=self.device,
            token=token,
            local_files_only=settings.offline,
        )
        self._model.eval()
        log.info("Loaded %s on %s in %.1fs", self.model_id, self.device, time.perf_counter() - t0)

    def unload(self) -> None:
        self._model = None
        self._processor = None
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def _transcribe_one(self, audio: np.ndarray, language: str) -> str:
        import torch

        inputs = self._processor.apply_transcription_request(
            audio, language=language, sampling_rate=SAMPLE_RATE_IN
        ).to(self._model.device, dtype=self._model.dtype)
        with torch.inference_mode():
            outputs = self._model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS)
        decoded = self._processor.decode(
            outputs, skip_special_tokens=True, audio_chunk_index=inputs["audio_chunk_index"]
        )
        return decoded[0].strip() if decoded else ""

    def transcribe(self, audio: np.ndarray, language: str = "ar") -> Transcript:
        self.load()
        lang = "ar" if not language or language.strip().lower() == "auto" else language.strip()
        if audio.size == 0:
            return Transcript("", lang, 0.0, self.info.engine_id)
        pieces = [
            self._transcribe_one(chunk, lang) for chunk in chunk_long_audio(audio) if chunk.size
        ]
        return Transcript(
            " ".join(p for p in pieces if p),
            lang,
            len(audio) / SAMPLE_RATE_IN,
            self.info.engine_id,
        )


def build_gpu(device: str = "cuda:0") -> CohereAsr2:
    return CohereAsr2("cohere-asr-2", MODEL_ID, device, vram_mib=4500, rtf_estimate=0.08)


def build_nano_gpu(device: str = "cuda:0") -> CohereAsr2:
    return CohereAsr2(
        "cohere-asr-2-nano", NANO_MODEL_ID, device, vram_mib=1100, rtf_estimate=0.04
    )
