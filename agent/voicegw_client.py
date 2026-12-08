"""LiveKit Agents STT/TTS/LLM/VAD builders wired to local voicegw and LM Studio."""

from __future__ import annotations

import logging
import ssl
from typing import Any

import httpx
import openai as openai_sdk
from livekit.agents import NOT_GIVEN
from livekit.plugins import openai, silero

from agent.config import AppSettings

log = logging.getLogger(__name__)
_SSL_CONTEXT = ssl.create_default_context()


def check_voicegw_health(settings: AppSettings, timeout: float = 5.0) -> dict[str, Any]:
    """Verify voicegw /healthz before joining calls; log actionable hints if degraded."""
    try:
        resp = httpx.get(settings.voicegw_health_url, timeout=timeout)
        body = resp.json()
    except Exception as exc:
        log.error(
            "voicegw health check failed at %s (%s). Start it with: "
            "`python -m voicegw.cli serve --host 127.0.0.1 --port 8000`",
            settings.voicegw_health_url,
            exc,
        )
        raise RuntimeError(
            f"voicegw is unreachable at {settings.voicegw_health_url}: {exc}"
        ) from exc

    status = body.get("status")
    if resp.status_code != 200 or status != "ok":
        errors = body.get("errors") or {}
        for kind, detail in errors.items():
            log.error(
                "voicegw %s engine unavailable (%s): %s | Hint: %s",
                kind.upper(),
                detail.get("engine"),
                detail.get("reason"),
                detail.get("hint", "Check voicegw logs"),
            )
        if errors:
            raise RuntimeError(f"voicegw degraded ({status}): {errors}")
        log.warning("voicegw reported non-ok health status: %s", body)

    log.info(
        "voicegw healthy: profile=%s residency=%s stt=%s tts=%s",
        body.get("profile"),
        body.get("residency"),
        (body.get("asr_engine") or {}).get("engine_id"),
        (body.get("tts_engine") or {}).get("engine_id"),
    )
    return body


def _local_openai_client(
    base_url: str, api_key: str, read_timeout: float = 60.0
) -> openai_sdk.AsyncClient:
    """Create an AsyncOpenAI client with generous local read timeout for CPU/GPU inference."""
    return openai_sdk.AsyncClient(
        max_retries=0,
        api_key=api_key,
        base_url=base_url,
        http_client=httpx.AsyncClient(
            verify=_SSL_CONTEXT,
            timeout=httpx.Timeout(connect=15.0, read=read_timeout, write=15.0, pool=5.0),
            follow_redirects=True,
            limits=httpx.Limits(
                max_connections=50,
                max_keepalive_connections=50,
                keepalive_expiry=120,
            ),
        ),
    )


def build_vad() -> silero.VAD:
    """Silero VAD tuned to keep a sentence in one segment and avoid clipped word onsets."""
    return silero.VAD.load(
        min_speech_duration=0.20,
        min_silence_duration=0.90,
        prefix_padding_duration=0.50,
    )


def build_stt(settings: AppSettings, vad: silero.VAD) -> openai.STT:
    """Configure LiveKit STT against voicegw /v1/audio/transcriptions."""
    auto_lang = settings.voicegw_default_language.strip().lower() in {"", "auto"}
    client = _local_openai_client(
        base_url=settings.voicegw_base_url,
        api_key=settings.voicegw_api_key,
        read_timeout=60.0,
    )
    return openai.STT(
        model=settings.voicegw_asr_engine,
        language="ar" if auto_lang else settings.voicegw_default_language,
        detect_language=auto_lang,
        base_url=settings.voicegw_base_url,
        api_key=settings.voicegw_api_key,
        client=client,
        use_realtime=False,
        vad=vad,
    )


def build_tts(settings: AppSettings) -> openai.TTS:
    """Configure LiveKit TTS against voicegw /v1/audio/speech (streaming PCM 24 kHz)."""
    client = _local_openai_client(
        base_url=settings.voicegw_base_url,
        api_key=settings.voicegw_api_key,
        read_timeout=60.0,
    )
    return openai.TTS(
        model=settings.voicegw_tts_engine,
        voice=settings.voicegw_tts_voice,
        sample_rate=24000,
        response_format="pcm",
        base_url=settings.voicegw_base_url,
        api_key=settings.voicegw_api_key,
        client=client,
    )


def build_llm(settings: AppSettings) -> openai.LLM:
    """Configure pluggable OpenAI-compatible LLM (LM Studio / Ollama / OpenAI / Gemini)."""
    extra_body: dict[str, Any] = {}
    if settings.llm_reasoning_effort.strip():
        extra_body["reasoning_effort"] = settings.llm_reasoning_effort.strip()

    client = _local_openai_client(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        read_timeout=90.0,
    )
    return openai.LLM(
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        temperature=settings.llm_temperature,
        client=client,
        extra_body=extra_body if extra_body else NOT_GIVEN,
    )
