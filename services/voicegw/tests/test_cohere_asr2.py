import numpy as np

from voicegw.common.config import Profile, ProfileResolution, Settings
from voicegw.engines import registry
from voicegw.engines.cohere_asr2 import CohereAsr2


def test_registered():
    res = ProfileResolution(Profile.GPU, "test", "cuda:0")
    full = registry.build_stt(res, Settings(asr_engine="cohere-asr-2"))
    nano = registry.build_stt(res, Settings(asr_engine="cohere-asr-2-nano"))
    assert full.info.model_id == "CohereLabs/cohere-transcribe-2.0"
    assert nano.info.model_id == "CohereLabs/cohere-transcribe-2.0-nano"


def test_transcribe_with_fake_model():
    class Inputs(dict):
        def to(self, *_a, **_k):
            return self

    class Processor:
        def apply_transcription_request(self, audio, language, sampling_rate):
            self.language = language
            return Inputs(audio_chunk_index=[0])

        def decode(self, outputs, skip_special_tokens, audio_chunk_index):
            return [" مرحبا "]

    class Model:
        device = "cpu"
        dtype = None

        def generate(self, **_kw):
            return [[1]]

    engine = CohereAsr2("t", "m", "cpu", 0, 0.1)
    engine._model, engine._processor = Model(), Processor()
    result = engine.transcribe(np.ones(16000, dtype=np.float32) * 0.1, "auto")
    assert result.text == "مرحبا"
    assert engine._processor.language == "ar"
