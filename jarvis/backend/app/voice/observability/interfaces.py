"""Observability interfaces for the realtime voice runtime.

Why this file exists
- Provide a minimal contract for recording generation, transcription, buffering,
  and latency metrics without coupling the pipeline to any one sink implementation.

Orchestration responsibility
- Keep the protocol small and noopy-safe so all pipeline stages can emit metrics
  without performance impact or error handling burden.

Semantic stability implications
- Observability is advisory only. Failures in observation do not affect
  generation, transcription, or playback.

Latency implications
- All observation calls are designed to be fire-and-forget so they do not
  block realtime processing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(slots=True)
class TimingSample:
    """A single timing observation."""

    stage_name: str
    duration_seconds: float
    pipeline_id: str | None = None
    trace_id: str | None = None
    metadata: dict[str, Any] | None = None


class VoiceObservabilitySink(Protocol):
    """Minimal contract for recording realtime voice metrics."""

    # --- Generation timing ---
    def record_generation_timing(
        self,
        stage_name: str,
        duration_seconds: float,
        *,
        first_token_latency_seconds: float | None = None,
        chunk_count: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        """Record timing for a generation stage."""
        ...

    def record_generation_throughput(
        self,
        stage_name: str,
        *,
        tokens_per_second: float | None = None,
        chars_per_second: float | None = None,
        chunk_count: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        """Record throughput metrics for token generation."""
        ...

    def record_sentence_cadence(
        self,
        stage_name: str,
        elapsed_seconds: float,
        *,
        chunk_index: int = 0,
        buffer_size: int = 0,
        boundary_reason: str = "unknown",
        pipeline_id: str | None = None,
    ) -> None:
        """Record timing between sentence chunk emissions."""
        ...

    # --- STT timing ---
    def record_stt_decode_latency(
        self,
        stage_name: str,
        decode_latency_seconds: float,
        *,
        audio_duration_seconds: float = 0.0,
        pipeline_id: str | None = None,
    ) -> None:
        """Record latency for a single STT decode pass."""
        ...

    def record_transcription_window(
        self,
        stage_name: str,
        *,
        window_size: int = 0,
        buffer_depth: int = 0,
        transcript_length: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        """Record state of the transcription window."""
        ...

    def record_transcription_throughput(
        self,
        stage_name: str,
        chars_per_second: float,
        *,
        pipeline_id: str | None = None,
    ) -> None:
        """Record character throughput for transcription."""
        ...

    def record_transcript_revision(
        self,
        stage_name: str,
        old_text: str,
        new_text: str,
        *,
        revision_index: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        """Record a transcript change event."""
        ...

    def record_partial_transcript_frequency(
        self,
        stage_name: str,
        partial_event_count: int,
        *,
        interval_seconds: float = 0.0,
        pipeline_id: str | None = None,
    ) -> None:
        """Record partial transcript event frequency."""
        ...

    # --- Latency ---
    def record_latency(
        self,
        name: str,
        duration_seconds: float,
        *,
        pipeline_id: str | None = None,
        stage_name: str | None = None,
        trace_id: str | None = None,
    ) -> None:
        """Record a generic latency sample."""
        ...

    # --- Interruption ---
    def record_interruption_timing(
        self,
        stage_name: str,
        elapsed_seconds: float,
        *,
        reason: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        """Record timing of an interruption event."""
        ...

    # --- Queue and buffering ---
    def record_queue_depth(
        self,
        queue_name: str,
        current_size: int,
        *,
        maxsize: int = 0,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        """Record current queue depth."""
        ...

    def record_buffer_state(
        self,
        buffer_name: str,
        current_size: int,
        buffered_duration_seconds: float,
        *,
        maxsize: int = 0,
        max_duration_seconds: float = 0.0,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        """Record audio buffer state."""
        ...

    def record_dropped_chunks(
        self,
        stage_name: str,
        count: int,
        *,
        reason: str | None = None,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        """Record chunks dropped due to overflow or policy."""
        ...

    def record_overflow_event(
        self,
        stage_name: str,
        overflow_policy: str,
        *,
        queue_size: int = 0,
        queue_maxsize: int = 0,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Record an overflow event on a bounded queue."""
        ...


class NoopVoiceObservability:
    """Observability sink that does nothing. Safe for production realtime paths."""

    def record_generation_timing(
        self,
        stage_name: str,
        duration_seconds: float,
        *,
        first_token_latency_seconds: float | None = None,
        chunk_count: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_generation_throughput(
        self,
        stage_name: str,
        *,
        tokens_per_second: float | None = None,
        chars_per_second: float | None = None,
        chunk_count: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_sentence_cadence(
        self,
        stage_name: str,
        elapsed_seconds: float,
        *,
        chunk_index: int = 0,
        buffer_size: int = 0,
        boundary_reason: str = "unknown",
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_stt_decode_latency(
        self,
        stage_name: str,
        decode_latency_seconds: float,
        *,
        audio_duration_seconds: float = 0.0,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_transcription_window(
        self,
        stage_name: str,
        *,
        window_size: int = 0,
        buffer_depth: int = 0,
        transcript_length: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_transcription_throughput(
        self,
        stage_name: str,
        chars_per_second: float,
        *,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_transcript_revision(
        self,
        stage_name: str,
        old_text: str,
        new_text: str,
        *,
        revision_index: int = 0,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_partial_transcript_frequency(
        self,
        stage_name: str,
        partial_event_count: int,
        *,
        interval_seconds: float = 0.0,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_latency(
        self,
        name: str,
        duration_seconds: float,
        *,
        pipeline_id: str | None = None,
        stage_name: str | None = None,
        trace_id: str | None = None,
    ) -> None:
        pass

    def record_interruption_timing(
        self,
        stage_name: str,
        elapsed_seconds: float,
        *,
        reason: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_queue_depth(
        self,
        queue_name: str,
        current_size: int,
        *,
        maxsize: int = 0,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_buffer_state(
        self,
        buffer_name: str,
        current_size: int,
        buffered_duration_seconds: float,
        *,
        maxsize: int = 0,
        max_duration_seconds: float = 0.0,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_dropped_chunks(
        self,
        stage_name: str,
        count: int,
        *,
        reason: str | None = None,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
    ) -> None:
        pass

    def record_overflow_event(
        self,
        stage_name: str,
        overflow_policy: str,
        *,
        queue_size: int = 0,
        queue_maxsize: int = 0,
        trace_id: str | None = None,
        pipeline_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        pass
