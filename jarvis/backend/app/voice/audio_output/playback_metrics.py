"""Simple playback metrics helpers and dataclasses.

Expose lightweight helpers that bridge into the pipeline observability
sink. Kept small so recording calls are fire-and-forget and safe in hot paths.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.voice.observability.interfaces import VoiceObservabilitySink, NoopVoiceObservability


@dataclass(slots=True)
class PlaybackMetrics:
    observability: VoiceObservabilitySink | None = None

    def _sink(self) -> VoiceObservabilitySink:
        return self.observability or NoopVoiceObservability()

    def record_startup_latency(self, stage: str, seconds: float, *, pipeline_id: str | None = None) -> None:
        try:
            self._sink().record_latency(stage + ".startup", seconds, pipeline_id=pipeline_id, stage_name=stage)
        except Exception:
            pass

    def record_device_buffer(self, current_size: int, buffered_seconds: float, *, pipeline_id: str | None = None) -> None:
        try:
            self._sink().record_buffer_state("playback_device", current_size, buffered_seconds, maxsize=0, max_duration_seconds=0.0, pipeline_id=pipeline_id)
        except Exception:
            pass

    def record_interruption(self, stage: str, elapsed_seconds: float, *, reason: str | None = None, pipeline_id: str | None = None) -> None:
        try:
            self._sink().record_interruption_timing(stage, elapsed_seconds, reason=reason, pipeline_id=pipeline_id)
        except Exception:
            pass

    def record_underrun(self, stage: str, *, pipeline_id: str | None = None) -> None:
        try:
            self._sink().record_overflow_event(stage + ".underrun", "underrun", queue_size=0, queue_maxsize=0, pipeline_id=pipeline_id)
        except Exception:
            pass
