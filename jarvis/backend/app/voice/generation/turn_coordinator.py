"""Lightweight conversational turn coordination.

Why this file exists
- Give the realtime generation pipeline a small, explicit owner for when a
  transcript is stable enough to start generation and when interruptions should
  end the turn.

Orchestration responsibility
- Track one turn at a time, gate generation on transcript stability, and keep a
  minimal snapshot of the active conversational state.

Conversational timing implications
- The coordinator only stores monotonic timestamps and avoids any heavy state
  machine so it can stay close to the turn boundary.

Interruption implications
- Interruption state is recorded immediately and can block new generation
  without waiting on downstream cleanup.

Semantic stability tradeoffs
- The rules are intentionally simple and deterministic so the pipeline is easy
  to reason about during low-latency speech turns.

Latency implications
- Stability checks are fast string heuristics rather than planner-level logic.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.voice.buffering.timing import monotonic_now

from .token_models import GenerationRequest, InterruptionMetadata


@dataclass(slots=True)
class TurnStateSnapshot:
	turn_id: str | None = None
	conversation_id: str | None = None
	transcript_text: str = ""
	transcript_is_final: bool = False
	stable_enough_to_generate: bool = False
	generation_started: bool = False
	interrupted: bool = False
	interruption: InterruptionMetadata | None = None
	started_at_seconds: float = field(default_factory=monotonic_now)
	updated_at_seconds: float = field(default_factory=monotonic_now)
	completed_at_seconds: float | None = None


@dataclass(slots=True)
class TurnDecision:
	should_generate: bool
	stable_enough_to_generate: bool
	reason: str


class TurnCoordinator:
	"""Track whether one conversational turn is ready to generate."""

	def __init__(self, *, require_final_transcript: bool = True, min_partial_chars: int = 12, min_partial_tokens: int = 3, name: str = "turn_coordinator") -> None:
		self._require_final_transcript = require_final_transcript
		self._min_partial_chars = min_partial_chars
		self._min_partial_tokens = min_partial_tokens
		self._name = name
		self._state = TurnStateSnapshot()

	@property
	def name(self) -> str:
		return self._name

	@property
	def state(self) -> TurnStateSnapshot:
		return self._state

	def reset(self) -> None:
		self._state = TurnStateSnapshot()

	def evaluate(self, request: GenerationRequest) -> TurnDecision:
		"""Update turn state and decide whether generation should start."""

		text = request.transcript_text.strip()
		stable_enough = request.stable_enough_to_generate
		if request.transcript_is_final:
			stable_enough = True
		elif self._require_final_transcript:
			stable_enough = False
		else:
			stable_enough = stable_enough and len(text) >= self._min_partial_chars and len(text.split()) >= self._min_partial_tokens

		reason = "ready"
		if not text:
			reason = "empty_transcript"
			stable_enough = False
		elif request.interruption is not None:
			reason = "interrupted"
			stable_enough = False

		should_generate = stable_enough and not self._state.interrupted and bool(request.messages)
		if not should_generate and reason == "ready":
			reason = "not_stable_enough"

		self._state.turn_id = request.turn_id
		self._state.conversation_id = request.conversation_id or (request.request_context.conversation_id if request.request_context else None)
		self._state.transcript_text = text
		self._state.transcript_is_final = request.transcript_is_final
		self._state.stable_enough_to_generate = stable_enough
		self._state.interruption = request.interruption
		self._state.updated_at_seconds = monotonic_now()
		return TurnDecision(should_generate=should_generate, stable_enough_to_generate=stable_enough, reason=reason)

	def begin_generation(self, request: GenerationRequest) -> None:
		self._state.turn_id = request.turn_id
		self._state.conversation_id = request.conversation_id or (request.request_context.conversation_id if request.request_context else None)
		self._state.generation_started = True
		self._state.interrupted = False
		self._state.updated_at_seconds = monotonic_now()

	def mark_interrupted(self, interruption: InterruptionMetadata | None) -> None:
		self._state.interrupted = True
		self._state.interruption = interruption
		if interruption is not None:
			interruption.propagated_at_seconds = monotonic_now()
		self._state.updated_at_seconds = monotonic_now()

	def complete_generation(self) -> None:
		self._state.generation_started = False
		self._state.completed_at_seconds = monotonic_now()
		self._state.updated_at_seconds = monotonic_now()