"""Simple turn detection for live microphone input."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TurnDecisionKind(str, Enum):
	TURN_STARTED = "turn_started"
	TURN_CONTINUES = "turn_continues"
	TURN_READY = "turn_ready"
	INTERRUPTION_REQUESTED = "interruption_requested"
	SILENCE_CONTINUES = "silence_continues"


@dataclass(slots=True)
class TurnDecision:
	kind: TurnDecisionKind
	reason: str
	speech_chunks: int = 0
	silence_seconds: float = 0.0
	should_interrupt: bool = False
	turn_index: int = 0


@dataclass(slots=True)
class TurnDetectorConfig:
	minimum_speech_chunks: int = 2
	trailing_silence_seconds: float = 0.45
	interrupt_on_voice_activity: bool = True


@dataclass(slots=True)
class TurnState:
	is_speaking: bool = False
	speech_chunks: int = 0
	silence_seconds: float = 0.0
	turn_index: int = 0


class TurnDetector:
	"""Track a single speech turn with bounded trailing silence."""

	def __init__(self, config: TurnDetectorConfig | None = None) -> None:
		self._config = config or TurnDetectorConfig()
		self._state = TurnState()

	@property
	def state(self) -> TurnState:
		return self._state

	def update(self, *, is_voice_activity: bool, chunk_duration_seconds: float, interrupt_active: bool = False) -> list[TurnDecision]:
		decisions: list[TurnDecision] = []
		state = self._state

		if is_voice_activity:
			if not state.is_speaking:
				state.is_speaking = True
				state.silence_seconds = 0.0
				state.speech_chunks = 0
				state.turn_index += 1
				decisions.append(
					TurnDecision(
						kind=TurnDecisionKind.TURN_STARTED,
						reason="voice_activity_started",
						turn_index=state.turn_index,
					)
				)
			state.speech_chunks += 1
			state.silence_seconds = 0.0
			decisions.append(
				TurnDecision(
					kind=TurnDecisionKind.TURN_CONTINUES,
					reason="voice_activity_continues",
					speech_chunks=state.speech_chunks,
					turn_index=state.turn_index,
				)
			)
			if interrupt_active and self._config.interrupt_on_voice_activity:
				decisions.append(
					TurnDecision(
						kind=TurnDecisionKind.INTERRUPTION_REQUESTED,
						reason="voice_activity",
						speech_chunks=state.speech_chunks,
						should_interrupt=True,
						turn_index=state.turn_index,
					)
				)
			return decisions

		if not state.is_speaking:
			decisions.append(
				TurnDecision(
					kind=TurnDecisionKind.SILENCE_CONTINUES,
					reason="idle_silence",
					turn_index=state.turn_index,
				)
			)
			return decisions

		state.silence_seconds += max(0.0, chunk_duration_seconds)
		if state.silence_seconds >= self._config.trailing_silence_seconds and state.speech_chunks >= self._config.minimum_speech_chunks:
			decisions.append(
				TurnDecision(
					kind=TurnDecisionKind.TURN_READY,
					reason="trailing_silence_reached",
					speech_chunks=state.speech_chunks,
					silence_seconds=state.silence_seconds,
					turn_index=state.turn_index,
				)
			)
			self._state = TurnState(turn_index=state.turn_index)
			return decisions

		decisions.append(
			TurnDecision(
				kind=TurnDecisionKind.SILENCE_CONTINUES,
				reason="awaiting_more_silence",
				speech_chunks=state.speech_chunks,
				silence_seconds=state.silence_seconds,
				turn_index=state.turn_index,
			)
		)
		return decisions
