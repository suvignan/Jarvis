"""Typed models for the realtime generation pipeline.

Why this file exists
- Keep token, chunk, timing, and interruption metadata separate from provider
  transport details so the orchestration layer can stay deterministic.

Orchestration responsibility
- Represent generation requests and incremental stream events in one small
  vocabulary that the streamer, chunker, and turn coordinator can share.

Conversational timing implications
- Timing fields use monotonic seconds so first-token and chunk-cadence math is
  stable even when wall-clock time changes.

Interruption implications
- Interruption metadata is carried alongside events so cancellation can be
  observed without coupling to any one provider.

Semantic stability tradeoffs
- The models are intentionally passive. Stability rules live in the chunker and
  stabilizer, not in the data structures.

Latency implications
- The dataclasses stay lightweight so the streaming hot path can construct them
  cheaply for every token and chunk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Sequence

from app.ai.schemas.ai_response import AIChatMessage, AIRequestContext
from app.voice.buffering.timing import monotonic_now


class SentenceBoundaryReason(str, Enum):
	"""Common reasons a response chunk can be emitted."""

	PUNCTUATION = "punctuation"
	LINE_BREAK = "line_break"
	CLAUSE = "clause"
	MAX_BUFFER = "max_buffer"
	FINAL = "final"
	UNKNOWN = "unknown"


@dataclass(slots=True, kw_only=True)
class GenerationTiming:
	"""Monotonic timing metadata for one streamed generation."""

	generation_started_at: float = field(default_factory=monotonic_now)
	first_token_at: float | None = None
	last_token_at: float | None = None
	first_chunk_at: float | None = None
	completed_at: float | None = None
	cancelled_at: float | None = None
	queue_wait_seconds_total: float = 0.0
	token_count: int = 0
	chunk_count: int = 0
	response_char_count: int = 0

	@property
	def first_token_latency_seconds(self) -> float | None:
		if self.first_token_at is None:
			return None
		return max(0.0, self.first_token_at - self.generation_started_at)

	@property
	def generation_duration_seconds(self) -> float | None:
		finished_at = self.completed_at or self.cancelled_at or self.last_token_at
		if finished_at is None:
			return None
		return max(0.0, finished_at - self.generation_started_at)


@dataclass(slots=True, kw_only=True)
class InterruptionMetadata:
	"""Cancellation details that can be attached to generation events."""

	reason: str
	source: str | None = None
	active_stage: str | None = None
	requested_at_seconds: float = field(default_factory=monotonic_now)
	propagated_at_seconds: float | None = None
	cancelled_at_seconds: float | None = None
	trace_id: str | None = None
	pipeline_id: str | None = None


@dataclass(slots=True, kw_only=True)
class GenerationRequest:
	"""Input envelope for a single conversational generation turn."""

	messages: Sequence[AIChatMessage] = field(default_factory=tuple)
	request_context: AIRequestContext | None = None
	conversation_id: str | None = None
	turn_id: str | None = None
	transcript_text: str = ""
	transcript_is_final: bool = True
	stable_enough_to_generate: bool = True
	interruption: InterruptionMetadata | None = None
	metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True, kw_only=True)
class PartialTokenEvent:
	"""Incremental provider output before the response is segmented."""

	token: str
	token_index: int
	accumulated_text: str
	provider_name: str
	model_name: str | None = None
	is_final: bool = False
	finish_reason: str | None = None
	timing: GenerationTiming = field(default_factory=GenerationTiming)
	interruption: InterruptionMetadata | None = None


@dataclass(slots=True, kw_only=True)
class SentenceBoundaryEvent:
	"""Marks the point where a buffered response becomes speakable."""

	text: str
	boundary_reason: SentenceBoundaryReason
	chunk_index: int
	token_count: int
	provider_name: str
	model_name: str | None = None
	is_terminal: bool = False
	timing: GenerationTiming = field(default_factory=GenerationTiming)
	interruption: InterruptionMetadata | None = None


@dataclass(slots=True, kw_only=True)
class FinalizedResponseChunk:
	"""Stable chunk emitted after sentence segmentation and buffering checks."""

	text: str
	chunk_index: int
	token_count: int
	boundary_reason: SentenceBoundaryReason
	provider_name: str
	model_name: str | None = None
	is_final: bool = False
	timing: GenerationTiming = field(default_factory=GenerationTiming)
	interruption: InterruptionMetadata | None = None


GenerationStreamItem = PartialTokenEvent | SentenceBoundaryEvent | FinalizedResponseChunk