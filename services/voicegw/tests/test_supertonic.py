import numpy as np
import pytest

from voicegw.common.config import Profile, ProfileResolution, Settings
from voicegw.common.protocols import Voice
from voicegw.engines import registry
from voicegw.engines.supertonic_tts import (
    SupertonicTts,
    configure_onnx_providers,
)


class FakeTts:
    sample_rate = 44100

    def __init__(self):
        self.calls = []

    def get_voice_style(self, voice_name):
        return f"style-{voice_name}"

    def synthesize(self, text, voice_style, total_steps, lang):
        self.calls.append((text, voice_style, lang))
        return np.ones((1, 4410), dtype=np.float32), [0.1]


def test_registered_on_cpu():
    engine = registry.build_tts(
        ProfileResolution(Profile.CPU, "test", "cpu"), Settings(tts_engine="supertonic")
    )
    assert engine.info.device == "cpu"
    assert engine.info.allocator == "none"


def test_registered_on_gpu():
    engine = registry.build_tts(
        ProfileResolution(Profile.GPU, "test", "cuda:0"), Settings(tts_engine="supertonic")
    )
    assert engine.info.device == "cuda:0"
    assert engine.info.allocator == "onnxruntime"


def test_gpu_provider_is_required_when_gpu_requested():
    class Loader:
        DEFAULT_ONNX_PROVIDERS = ["CPUExecutionProvider"]

    with pytest.raises(RuntimeError, match="no CUDAExecutionProvider"):
        configure_onnx_providers(True, ["CPUExecutionProvider"], Loader)


def test_gpu_provider_is_configured_with_cpu_fallback():
    class Loader:
        DEFAULT_ONNX_PROVIDERS = ["CPUExecutionProvider"]

    providers = configure_onnx_providers(
        True, ["CUDAExecutionProvider", "CPUExecutionProvider"], Loader
    )
    assert providers == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert providers == Loader.DEFAULT_ONNX_PROVIDERS


def test_voice_mapping_and_resample():
    engine = SupertonicTts()
    engine._tts = FakeTts()
    chunks = list(engine.synthesize("مرحبا", Voice(id="st_m2", label="m", language="ar")))
    assert engine._tts.calls[0] == ("مرحبا", "style-M2", "ar")
    assert chunks[-1].is_final
    assert chunks[0].sample_rate == 24000
    assert len(chunks[0].samples) == 2400


def test_rejects_other_voices():
    engine = SupertonicTts()
    assert engine.supports(Voice(id="st_f1", label="f"))
    assert not engine.supports(Voice(id="female_msa", label="x"))
    with pytest.raises(ValueError, match="does not support"):
        list(engine.synthesize("x", Voice(id="female_msa", label="x")))
