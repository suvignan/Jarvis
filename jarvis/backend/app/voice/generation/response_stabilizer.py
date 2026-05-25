"""Deterministic rules for deciding when a streamed fragment is stable.

Why this file exists
- Prevent the streaming pipeline from emitting every small delta as if it were
  immediately speakable.

Orchestration responsibility
- Apply simple, explicit thresholds that balance latency against noisy chunk
  churn.

Conversational timing implications
- The stabilizer prefers punctuation or enough buffered text before emission,
  but still allows forced flushes on completion.

Interruption implications
- The rules are synchronous and side-effect free, so cancellation can happen in
  the caller without any hidden buffering state.

Semantic stability tradeoffs
- We intentionally favor conservative emission for tiny fragments so the
  downstream cadence stays readable.

Latency implications
- The checks are pure string operations and stay cheap enough for every token.
"""

from __future__ import annotations

from dataclasses import dataclass

from .token_models import SentenceBoundaryReason


@dataclass(slots=True)
class ResponseStabilizerConfig:
	"""Thresholds that keep chunk emission low-latency but not noisy."""

	min_chunk_chars: int = 16
	min_chunk_tokens: int = 3
	min_sentence_chars: int = 12
	max_buffer_chars: int = 240
	min_flush_chars: int = 1


@dataclass(slots=True)
class StabilityDecision:
	"""Small explanation of whether a fragment should be emitted."""

	should_emit: bool
	reason: SentenceBoundaryReason
	required_chars: int
	required_tokens: int


class ResponseStabilizer:
	"""Deterministic emission gate for speakable fragments."""

	def __init__(self, *, config: ResponseStabilizerConfig | None = None, name: str = "response_stabilizer") -> None:
		self._config = config or ResponseStabilizerConfig()
		self._name = name

	@property
	def name(self) -> str:
		return self._name

	@property
	def config(self) -> ResponseStabilizerConfig:
		return self._config

	def should_emit(
		self,
		text: str,
		*,
		token_count: int,
		boundary_reason: SentenceBoundaryReason = SentenceBoundaryReason.UNKNOWN,
		is_final: bool = False,
	) -> StabilityDecision:
		normalized = text.strip()
		char_count = len(normalized)

		if not normalized:
			return StabilityDecision(False, boundary_reason, self._config.min_flush_chars, self._config.min_chunk_tokens)

		if is_final:
			return StabilityDecision(True, SentenceBoundaryReason.FINAL, self._config.min_flush_chars, 0)

		if char_count >= self._config.max_buffer_chars:
			return StabilityDecision(True, SentenceBoundaryReason.MAX_BUFFER, self._config.max_buffer_chars, self._config.min_chunk_tokens)

		if boundary_reason in {SentenceBoundaryReason.LINE_BREAK, SentenceBoundaryReason.PUNCTUATION}:
			if char_count >= self._config.min_sentence_chars or token_count >= self._config.min_chunk_tokens:
				return StabilityDecision(True, boundary_reason, self._config.min_sentence_chars, self._config.min_chunk_tokens)

		if boundary_reason == SentenceBoundaryReason.CLAUSE:
			if char_count >= self._config.min_chunk_chars and token_count >= self._config.min_chunk_tokens:
				return StabilityDecision(True, boundary_reason, self._config.min_chunk_chars, self._config.min_chunk_tokens)

		return StabilityDecision(
			char_count >= self._config.min_chunk_chars and token_count >= self._config.min_chunk_tokens,
			boundary_reason,
			self._config.min_chunk_chars,
			self._config.min_chunk_tokens,
		)