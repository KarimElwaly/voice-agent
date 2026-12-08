"""VoxCPM2 TTS (Apache-2.0, 2B, 30 languages incl. Arabic) running in-process on the GPU."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator

import numpy as np

from ..common.protocols import SAMPLE_RATE_OUT, AudioChunk, EngineInfo, Voice
from ..common.text_chunker import chunk_text, extract_speed_tags, parse_pause_ms

log = logging.getLogger(__name__)

MODEL_ID = "openbmb/VoxCPM2"
VRAM_MIB = 8000
CFG_VALUE = 2.0
#: Diffusion steps. The model card uses 10; fewer is faster at some quality cost.
NUM_STEP = 10
#: Steps for the chunk that gates playback start.
FIRST_CHUNK_NUM_STEP = 6


class VoxCpmTts:
    def __init__(self, device: str = "cuda:0") -> None:
        self.device = device
        self._model = None
        self.info = EngineInfo(
            engine_id="voxcpm2",
            model_id=MODEL_ID,
            device=device,
            dtype="bfloat16",
            rtf_estimate=0.3,
            realtime_capable=True,
            notes="Apache-2.0. Voice design, cloning, 30 languages; 48 kHz resampled to 24 kHz.",
            vram_mib=VRAM_MIB,
        )

    def load(self) -> None:
        if self._model is not None:
            return
        from voxcpm import VoxCPM

        t0 = time.perf_counter()
        self._model = VoxCPM.from_pretrained(MODEL_ID, load_denoiser=False)
        log.info("Loaded %s in %.1fs", MODEL_ID, time.perf_counter() - t0)

    def unload(self) -> None:
        self._model = None
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def supports(self, voice: Voice) -> bool:
        return "tiny-voca" not in voice.tags

    def _generate(self, text: str, voice: Voice, steps: int) -> np.ndarray:
        kwargs: dict[str, object] = {
            "cfg_value": CFG_VALUE,
            "inference_timesteps": steps,
        }
        if voice.is_clone:
            kwargs["reference_wav_path"] = voice.ref_audio
            if voice.ref_text:
                kwargs["prompt_wav_path"] = voice.ref_audio
                kwargs["prompt_text"] = voice.ref_text
        elif voice.description:
            text = f"({voice.description}){text}"
        audio = self._model.generate(text=text, **kwargs)
        return self._to_output_rate(np.asarray(audio, dtype=np.float32))

    def _to_output_rate(self, samples: np.ndarray) -> np.ndarray:
        rate = int(self._model.tts_model.sample_rate)
        if rate == SAMPLE_RATE_OUT or len(samples) == 0:
            return samples
        import librosa

        return librosa.resample(samples, orig_sr=rate, target_sr=SAMPLE_RATE_OUT).astype(
            np.float32
        )

    def synthesize(self, text: str, voice: Voice, urgent: bool = False) -> Iterator[AudioChunk]:
        self.load()
        chunks = chunk_text(text)
        if not chunks:
            yield AudioChunk(np.zeros(0, dtype=np.float32), SAMPLE_RATE_OUT, is_final=True)
            return

        for i, piece in enumerate(chunks):
            is_final = i == len(chunks) - 1
            pause_ms = parse_pause_ms(piece)
            if pause_ms is not None:
                samples = np.zeros(int(SAMPLE_RATE_OUT * pause_ms / 1000.0), dtype=np.float32)
                yield AudioChunk(samples, SAMPLE_RATE_OUT, is_final=is_final)
                continue

            clean_piece, speed = extract_speed_tags(piece)
            if not clean_piece:
                continue

            steps = FIRST_CHUNK_NUM_STEP if (urgent and i == 0) else NUM_STEP
            samples = self._generate(clean_piece, voice, steps)
            if speed != 1.0 and len(samples) > 0:
                import librosa

                samples = librosa.effects.time_stretch(samples, rate=speed)
            yield AudioChunk(samples, SAMPLE_RATE_OUT, is_final=is_final)


def build_gpu(device: str = "cuda:0") -> VoxCpmTts:
    return VoxCpmTts(device)
