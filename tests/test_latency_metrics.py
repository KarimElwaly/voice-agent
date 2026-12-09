from __future__ import annotations

import logging

from agent.main import _log_latency_metrics
from livekit.agents import MetricsCollectedEvent
from livekit.agents.metrics import EOUMetrics, LLMMetrics, TTSMetrics


def test_log_latency_metrics(caplog):
    events = [
        MetricsCollectedEvent(
            metrics=EOUMetrics(
                timestamp=0,
                end_of_utterance_delay=0.8,
                transcription_delay=0.12,
                on_user_turn_completed_delay=0.01,
            )
        ),
        MetricsCollectedEvent(
            metrics=LLMMetrics(
                label="llm",
                request_id="llm-1",
                timestamp=0,
                duration=1.25,
                ttft=0.32,
                cancelled=False,
                completion_tokens=20,
                prompt_tokens=100,
                prompt_cached_tokens=0,
                total_tokens=120,
                tokens_per_second=16,
            )
        ),
        MetricsCollectedEvent(
            metrics=TTSMetrics(
                label="tts",
                request_id="tts-1",
                timestamp=0,
                ttfb=0.21,
                duration=0.9,
                audio_duration=1.1,
                cancelled=False,
                characters_count=42,
                streamed=True,
            )
        ),
    ]

    with caplog.at_level(logging.INFO, logger="support-agent"):
        for event in events:
            _log_latency_metrics("CALL-TEST", event)

    assert "[CALL-TEST] Turn timing: end_of_utterance=800ms" in caplog.text
    assert "[CALL-TEST] LLM timing: total=1250ms first_token=320ms" in caplog.text
    assert "[CALL-TEST] TTS timing: total=900ms first_audio=210ms" in caplog.text
