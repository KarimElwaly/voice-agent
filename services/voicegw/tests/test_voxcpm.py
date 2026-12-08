import numpy as np

from voicegw.common.config import Profile, ProfileResolution, Settings
from voicegw.common.protocols import Voice
from voicegw.engines import registry
from voicegw.engines.voxcpm_tts import VoxCpmTts


class FakeModel:
    class tts_model:  # noqa: N801
        sample_rate = 48000

    def generate(self, text, **kwargs):
        self.text, self.kwargs = text, kwargs
        return np.ones(4800, dtype=np.float32)


def test_registered():
    engine = registry.build_tts(
        ProfileResolution(Profile.GPU, "test", "cuda:0"), Settings(tts_engine="voxcpm2")
    )
    assert engine.info.engine_id == "voxcpm2"


def test_design_prompt_and_resample():
    engine = VoxCpmTts()
    engine._model = FakeModel()
    voice = Voice(id="v", label="v", description="female, young adult")
    chunks = list(engine.synthesize("مرحبا", voice))
    assert engine._model.text == "(female, young adult)مرحبا"
    assert chunks[0].sample_rate == 24000
    assert len(chunks[0].samples) == 2400
    assert chunks[-1].is_final


def test_clone_kwargs():
    engine = VoxCpmTts()
    engine._model = FakeModel()
    voice = Voice(id="c", label="c", ref_audio="a.wav", ref_text="hi")
    list(engine.synthesize("test", voice))
    assert engine._model.kwargs["reference_wav_path"] == "a.wav"
    assert engine._model.kwargs["prompt_text"] == "hi"
