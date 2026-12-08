import httpx
import numpy as np
import pytest

from voicegw.common.config import Profile, ProfileResolution, Settings
from voicegw.common.protocols import EngineInfo, Voice
from voicegw.engines import registry
from voicegw.engines.tiny_voca_tts import TinyVocaTts
from voicegw.engines.voices import VoiceRegistry


def test_registered_and_runs_on_cpu():
    engine = registry.build_tts(
        ProfileResolution(Profile.GPU, "test", "cuda:0"),
        Settings(tts_engine="tiny-voca"),
    )
    assert engine.info.device == "cpu"
    assert engine.info.allocator == "none"


def test_voice_mapping_and_pcm():
    seen = []

    def handler(request):
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"status": "ok"})
        seen.append(request.read())
        return httpx.Response(200, content=np.array([0, 16384, -16384], dtype="<i2").tobytes())

    engine = TinyVocaTts()
    engine._client = httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(handler)
    )
    voice = VoiceRegistry().get("default")
    chunks = list(engine.synthesize("الـ meeting", voice))
    assert b"arzcs_female" in seen[0]
    assert chunks[0].sample_rate == 24000
    assert chunks[0].is_final
    np.testing.assert_allclose(chunks[0].samples, [0, 0.5, -0.5])
    engine.unload()


def test_female_and_male_are_registered():
    from pathlib import Path

    voices = VoiceRegistry(Path(__file__).resolve().parents[1] / "voices")
    engine = TinyVocaTts()
    assert engine.supports(voices.get("arzcs_female"))
    assert engine.supports(voices.get("arzcs_male"))


def test_explicit_voice_and_reject_other_voices():
    engine = TinyVocaTts()
    assert engine.supports(Voice(id="arzcs_male", label="male"))
    assert not engine.supports(Voice(id="TEST", label="clone", ref_audio="test.wav"))
    with pytest.raises(ValueError, match="does not support"):
        list(engine.synthesize("test", Voice(id="female_msa", label="other")))


def test_sidecar_errors_are_not_silenced():
    engine = TinyVocaTts()
    engine._client = httpx.Client(
        base_url="http://localhost",
        transport=httpx.MockTransport(lambda request: httpx.Response(503)),
    )
    with pytest.raises(httpx.HTTPStatusError):
        list(engine.synthesize("test", Voice(id="default", label="default")))
    engine.unload()


@pytest.mark.asyncio
async def test_core_preserves_tatweel_and_english_for_tiny_voca():
    from voicegw.core import VoiceCore

    class Tts:
        info = EngineInfo("tiny-voca", "fake", "cpu", "float32", 0.1, True, allocator="none")

        def supports(self, voice):
            return True

        def synthesize(self, text, voice, urgent=False):
            self.text = text
            from voicegw.common.protocols import AudioChunk
            yield AudioChunk(np.zeros(10), 24000, is_final=True)

    class Lexicon:
        def apply(self, text):
            raise AssertionError("Tiny Voca must receive the original text")

    core = VoiceCore(Settings())
    core.tts = Tts()
    core.lexicon = Lexicon()
    core.voices = VoiceRegistry()
    async for _ in core.synthesize("الـ meeting على Zoom"):
        pass
    assert core.tts.text == "الـ meeting على Zoom"


def test_cpu_tts_does_not_hide_known_gpu_memory_requirement():
    from voicegw.core import VoiceCore

    class Engine:
        def __init__(self, info):
            self.info = info

    core = VoiceCore(Settings())
    core.stt = Engine(EngineInfo("stt", "test", "cuda", "nf4", 0.1, True, vram_mib=1413))
    core.tts = TinyVocaTts()
    assert core._vram_needed() == 1413
