"""Typed transcript models for realtime streaming STT.

Why this file exists
- Centralize immutable transcript data structures so partial, final, and
  revision semantics stay explicit across the streaming STT pipeline.

Orchestration responsibility
- Represent unstable partials, stabilized prefixes, final emissions, and
  timing/confidence metadata in one place.

Realtime implications
- Partial transcripts are modeled as noisy and revision-prone by design.
- Timing fields use monotonic seconds so latency math remains stable.

Stability tradeoffs
- Partial events preserve the full evolving text, while revisions track what
  changed between decode passes.

Cancellation behavior
- Models are passive data only; cancellation is handled by the transcriber.

Latency implications
- Timing metadata is intentionally lightweight and cheap to construct.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TranscriptConfidence:
    """Confidence metadata for a transcript hypothesis."""

    score: float | None = None
    provider_name: str = "whisper.cpp"
    token_count: int | None = None


@dataclass(frozen=True, slots=True)
class TranscriptTiming:
    """Monotonic timing metadata for a transcript hypothesis."""

    window_start_seconds: float
    window_end_seconds: float
    decode_started_at: float
    decode_finished_at: float

    @property
    def window_duration_seconds(self) -> float:
        return max(0.0, self.window_end_seconds - self.window_start_seconds)

    @property
    def decode_latency_seconds(self) -> float:
        return max(0.0, self.decode_finished_at - self.decode_started_at)


@dataclass(frozen=True, slots=True)
class TranscriptRevision:
    """Tracks how a partial transcript changed from the last decode."""

    revision_index: int
    previous_text: str
    current_text: str
    stable_prefix: str
    unstable_suffix: str
    is_final: bool
    created_at_seconds: float
    chunk_start_index: int | None = None
    chunk_end_index: int | None = None


@dataclass(frozen=True, slots=True)
class TranscriptHypothesis:
    """Provider output before stabilization is applied."""

    text: str
    is_final: bool
    confidence: TranscriptConfidence
    timing: TranscriptTiming
    chunk_count: int
    window_name: str
    chunk_start_index: int | None = None
    chunk_end_index: int | None = None


@dataclass(frozen=True, slots=True)
class PartialTranscriptEvent:
    """Unstable transcript event emitted while decoding is still in flight."""

    text: str
    stable_prefix: str
    unstable_suffix: str
    confidence: TranscriptConfidence
    timing: TranscriptTiming
    revision: TranscriptRevision
    chunk_count: int
    window_name: str
    emitted_at_seconds: float


@dataclass(frozen=True, slots=True)
class FinalTranscriptEvent:
    """Final transcript event emitted after stabilization or flush."""

    text: str
    confidence: TranscriptConfidence
    timing: TranscriptTiming
    revision: TranscriptRevision
    chunk_count: int
    window_name: str
    emitted_at_seconds: float


TranscriptStreamItem = PartialTranscriptEvent | FinalTranscriptEvent
