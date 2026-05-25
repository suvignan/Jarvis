"""Typed models for the realtime synthesis and playback pipeline.

Why this file exists
- Keep synthesis requests, audio chunks, timing, and interruption metadata
  separate from TTS transport details so the orchestration layer stays
  deterministic.

Orchestration responsibility
- Represent synthesis requests and incremental audio delivery in a small
  vocabulary that the synthesizer, playback queue, and scheduler can share.

Audio timing implications
- Timing fields use monotonic seconds so first-chunk latency, synthesis
  throughput, and playback cadence math is stable.

Interruption implications
- Interruption metadata is carried alongside events so playback can be
  cancelled immediately without coupling to any one provider.

Playback ordering tradeoffs
- The models are intentionally passive. Playback logic lives in the coordinator
  and scheduler, not in the data structures.

Latency implications
- The dataclasses stay lightweight so synthesis hot paths can construct them
  cheaply for every chunk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Sequence

from app.voice.buffering.timing import monotonic_now
from app.voice.generation.token_models import GenerationTiming, InterruptionMetadata, FinalizedResponseChunk


class SynthesisStrategy(str, Enum):
    """How to handle synthesis requests."""

    STREAM = "stream"  # Synthesize and stream chunks
    BATCH = "batch"    # Collect and synthesize together
    IMMEDIATE = "immediate"  # Synthesize immediately


class AudioFormat(str, Enum):
    """Audio encoding format."""

    PCM_16KHZ_MONO = "pcm_16khz_mono"
    PCM_22KHZ_MONO = "pcm_22khz_mono"
    PCM_44KHZ_STEREO = "pcm_44khz_stereo"


@dataclass(slots=True, kw_only=True)
class SynthesisTiming:
    """Monotonic timing metadata for one synthesis pass."""

    synthesis_started_at: float = field(default_factory=monotonic_now)
    first_chunk_at: float | None = None
    last_chunk_at: float | None = None
    completed_at: float | None = None
    cancelled_at: float | None = None
    chunk_count: int = 0
    audio_samples_count: int = 0
    audio_duration_seconds: float = 0.0

    @property
    def first_chunk_latency_seconds(self) -> float | None:
        if self.first_chunk_at is None:
            return None
        return max(0.0, self.first_chunk_at - self.synthesis_started_at)

    @property
    def synthesis_duration_seconds(self) -> float | None:
        finished_at = self.completed_at or self.cancelled_at or self.last_chunk_at
        if finished_at is None:
            return None
        return max(0.0, finished_at - self.synthesis_started_at)


@dataclass(slots=True, kw_only=True)
class SynthesisRequest:
    """Request to synthesize a chunk of text into speech."""

    text: str
    request_id: str | None = None
    chunk_index: int = 0
    chunk_count_total: int = 0
    conversation_id: str | None = None
    turn_id: str | None = None
    provider_name: str = "piper"
    model_name: str | None = None
    speaker_id: int | None = None
    audio_format: AudioFormat = AudioFormat.PCM_16KHZ_MONO
    synthesis_strategy: SynthesisStrategy = SynthesisStrategy.STREAM
    generation_timing: GenerationTiming | None = None
    interruption: InterruptionMetadata | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True, kw_only=True)
class SynthesizedAudioChunk:
    """A chunk of synthesized audio ready for playback."""

    audio_bytes: bytes
    chunk_index: int
    audio_format: AudioFormat
    sample_rate_hz: int
    channel_count: int
    duration_seconds: float
    provider_name: str
    model_name: str | None = None
    speaker_id: int | None = None
    is_final: bool = False
    finish_reason: str | None = None
    request_id: str | None = None
    timing: SynthesisTiming = field(default_factory=SynthesisTiming)
    interruption: InterruptionMetadata | None = None


@dataclass(slots=True, kw_only=True)
class PlaybackEvent:
    """Event in the playback lifecycle."""

    event_type: str  # "start", "chunk", "complete", "interrupted"
    audio_chunk: SynthesizedAudioChunk | None = None
    timestamp_monotonic: float = field(default_factory=monotonic_now)
    queue_depth: int = 0
    latency_seconds: float = 0.0
    interruption: InterruptionMetadata | None = None


@dataclass(slots=True, kw_only=True)
class PlaybackMetadata:
    """Metadata for a queued playback item."""

    synthesis_request: SynthesisRequest
    audio_chunk: SynthesizedAudioChunk
    queued_at: float = field(default_factory=monotonic_now)
    playback_started_at: float | None = None
    playback_completed_at: float | None = None
    cancelled: bool = False
    reason: str | None = None


SynthesisStreamItem = SynthesizedAudioChunk | PlaybackEvent
