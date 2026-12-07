"""Shared configuration for the LiveKit support agent worker and FastAPI backend."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # voicegw endpoints
    voicegw_base_url: str = "http://127.0.0.1:8000/v1"
    voicegw_health_url: str = "http://127.0.0.1:8000/healthz"
    voicegw_api_key: str = "local-voicegw"
    voicegw_asr_engine: str = "faster-whisper"
    voicegw_tts_engine: str = "piper"
    voicegw_tts_voice: str = "default"
    voicegw_default_language: str = "auto"

    # Pluggable LLM (LM Studio / Ollama / OpenAI / Gemini OpenAI-compat)
    llm_base_url: str = "http://127.0.0.1:1234/v1"
    llm_api_key: str = "lm-studio"
    llm_model: str = "qwen/qwen3-4b-2507"
    llm_reasoning_effort: str = "none"
    llm_temperature: float = 0.2

    # LiveKit Server
    livekit_url: str = "ws://127.0.0.1:7880"
    livekit_http_url: str = "http://127.0.0.1:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret"
    agent_name: str = "support-agent"

    # Backend & storage
    backend_host: str = "127.0.0.1"
    backend_port: int = 8080
    backend_url: str = "http://127.0.0.1:8080"
    database_path: Path = Path("data/support.db")
    sops_dir: Path = Path("data/sops")
    faqs_path: Path = Path("data/faqs.yaml")

    # Optional webhook for logged suggestions
    suggestion_webhook_url: str = ""

    # SIP / VoIP defaults
    sip_trunk_name: str = "support-pbx-inbound"
    sip_inbound_numbers: str = ""
    sip_allowed_addresses: str = ""
    sip_auth_user: str = ""
    sip_auth_password: str = ""
    sip_default_transfer_target: str = "sip:100@192.168.1.10"


@lru_cache
def get_app_settings() -> AppSettings:
    return AppSettings()
