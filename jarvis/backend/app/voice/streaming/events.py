"""Typed events that flow through the realtime voice runtime.

The pipeline needs a single event vocabulary so buffering, observability, and
interruption handling can all reason about the same stream without depending on
the implementation details of any one stage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum

from app.voice.pipeline.state import PipelineState


def _utc_now() -> datetime:
	return datetime.now(tz=UTC)


class StreamEventKind(str, Enum):
	"""Top-level event categories that move across the runtime."""

	AUDIO_CHUNK = "audio_chunk"
	TRANSCRIPT = "transcript"
	LLM_TOKEN = "llm_token"
	TTS_CHUNK = "tts_chunk"
	PLAYBACK = "playback"
	INTERRUPTION = "interruption"
	PIPELINE_LIFECYCLE = "pipeline_lifecycle"


class PlaybackState(str, Enum):
	"""Playback progress states."""

	QUEUED = "queued"
	BUFFERING = "buffering"
	PLAYING = "playing"
	PAUSED = "paused"
	COMPLETED = "completed"
	STOPPED = "stopped"
	FAILED = "failed"


class InterruptionKind(str, Enum):
	"""Common interruption categories for voice pipelines."""

	USER_STOP = "user_stop"
	VOICE_ACTIVITY = "voice_activity"
	SYSTEM_SHUTDOWN = "system_shutdown"
	PIPELINE_RESET = "pipeline_reset"
	ERROR = "error"


@dataclass(slots=True, kw_only=True)
class VoiceEvent:
	"""Base event metadata shared by every stream event.

	Subclasses must set a class-level `_KIND` attribute to declare their
	deterministic event kind. Callers no longer pass `event_kind` at
	construction time; instead use the `event_kind` property.
	"""

	created_at: datetime = field(default_factory=_utc_now)
	trace_id: str | None = None
	pipeline_id: str | None = None
	sequence_index: int = 0

	# Each concrete subclass should set this constant.
	_KIND: StreamEventKind | None = None

	@property
	def event_kind(self) -> StreamEventKind:
		kind = getattr(self.__class__, "_KIND", None)
		if kind is None:
			raise ValueError(f"Event subclass {self.__class__.__name__} must set _KIND")
		return kind


@dataclass(slots=True, kw_only=True)
class AudioChunkEvent(VoiceEvent):
	"""Raw or normalized audio that should move to the next stage."""
	_KIND: StreamEventKind = StreamEventKind.AUDIO_CHUNK

	audio_bytes: bytes
	sample_rate_hz: int
	channels: int
	chunk_index: int = 0
	is_final: bool = False
	duration_seconds: float | None = None
	format_name: str = "pcm_s16le"


@dataclass(slots=True, kw_only=True)
class TranscriptEvent(VoiceEvent):
	"""Partial or final ASR text output."""
	_KIND: StreamEventKind = StreamEventKind.TRANSCRIPT

	text: str
	is_final: bool = False
	confidence: float | None = None
	language: str | None = None
	speaker: str | None = None
	chunk_index: int = 0


@dataclass(slots=True, kw_only=True)
class LLMTokenEvent(VoiceEvent):
	"""Incremental model output delivered token by token."""
	_KIND: StreamEventKind = StreamEventKind.LLM_TOKEN

	token: str
	token_index: int = 0
	is_final: bool = False
	finish_reason: str | None = None


@dataclass(slots=True, kw_only=True)
class TTSChunkEvent(VoiceEvent):
	"""Audio produced by synthesis and ready for playback buffering."""
	_KIND: StreamEventKind = StreamEventKind.TTS_CHUNK

	audio_bytes: bytes
	sample_rate_hz: int
	channels: int
	chunk_index: int = 0
	is_final: bool = False
	format_name: str = "wav"


@dataclass(slots=True, kw_only=True)
class PlaybackEvent(VoiceEvent):
	"""Playback progress and outcome events."""
	_KIND: StreamEventKind = StreamEventKind.PLAYBACK

	playback_state: PlaybackState
	position_seconds: float | None = None
	chunk_index: int = 0
	is_final: bool = False
	device_name: str | None = None


@dataclass(slots=True, kw_only=True)
class InterruptionEvent(VoiceEvent):
	"""An interruption that should stop or reshape the active pipeline."""
	_KIND: StreamEventKind = StreamEventKind.INTERRUPTION

	kind: InterruptionKind
	reason: str
	source: str | None = None
	is_user_initiated: bool = False
	active_stage: str | None = None


@dataclass(slots=True, kw_only=True)
class PipelineLifecycleEvent(VoiceEvent):
	"""Lifecycle state changes for the pipeline itself."""
	_KIND: StreamEventKind = StreamEventKind.PIPELINE_LIFECYCLE

	pipeline_state: PipelineState
	previous_state: PipelineState | None = None
	stage_name: str | None = None
	reason: str | None = None
	is_terminal: bool = False
