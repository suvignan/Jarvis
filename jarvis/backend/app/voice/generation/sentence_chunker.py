"""Incremental sentence chunking for realtime conversational responses.

Why this file exists
- Convert a token stream into speakable fragments without waiting for the full
  generation to complete.

Orchestration responsibility
- Buffer tokens, detect conservative sentence or clause boundaries, and emit
  stable chunks in a low-latency order.

Conversational timing implications
- The chunker prefers punctuation and newline boundaries, but can force a
  flush when the buffer grows too large.

Interruption implications
- The chunker does not own cancellation. It simply preserves its buffer until
  the caller stops feeding tokens or requests a final flush.

Semantic stability tradeoffs
- It is intentionally conservative about tiny fragments so chunks sound natural
  when handed off to a future speech stage.

Latency implications
- The implementation is pure in-memory string processing and cheap enough to
  run on every token delta.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .response_stabilizer import ResponseStabilizer, ResponseStabilizerConfig
from .token_models import FinalizedResponseChunk, PartialTokenEvent, SentenceBoundaryEvent, SentenceBoundaryReason


_SENTENCE_BOUNDARY_RE = re.compile(r"[.!?](?:['\")\]]+)?(?=\s|$)")
_LINE_BOUNDARY_RE = re.compile(r"(?:\r?\n)+")
_CLAUSE_BOUNDARY_RE = re.compile(r"[,;:](?=\s)")


@dataclass(slots=True)
class SentenceChunkerState:
	buffer_text: str = ""
	buffer_token_count: int = 0
	chunk_index: int = 0
	emitted_text: str = ""


class SentenceChunker:
	"""Build speakable chunks from incremental token deltas."""

	def __init__(self, *, stabilizer: ResponseStabilizer | None = None, config: ResponseStabilizerConfig | None = None, name: str = "sentence_chunker") -> None:
		self._stabilizer = stabilizer or ResponseStabilizer(config=config)
		self._name = name
		self._state = SentenceChunkerState()

	@property
	def name(self) -> str:
		return self._name

	@property
	def stabilizer(self) -> ResponseStabilizer:
		return self._stabilizer

	def reset(self) -> None:
		self._state = SentenceChunkerState()

	def process_token(self, token_event: PartialTokenEvent) -> list[SentenceBoundaryEvent | FinalizedResponseChunk]:
		"""Buffer one token delta and emit any stable chunks it unlocks."""

		events: list[SentenceBoundaryEvent | FinalizedResponseChunk] = []
		if token_event.token:
			self._state.buffer_text += token_event.token
			self._state.buffer_token_count += 1

		while True:
			boundary = self._select_boundary(self._state.buffer_text, self._state.buffer_token_count)
			if boundary is None:
				break

			boundary_index, boundary_reason = boundary
			emitted_text = self._state.buffer_text[:boundary_index].strip()
			if not emitted_text:
				break

			decision = self._stabilizer.should_emit(
				emitted_text,
				token_count=self._state.buffer_token_count,
				boundary_reason=boundary_reason,
				is_final=token_event.is_final,
			)
			if not decision.should_emit:
				break

			remainder = self._state.buffer_text[boundary_index:].lstrip()
			chunk_index = self._state.chunk_index
			buffer_token_count = self._state.buffer_token_count
			self._state.chunk_index += 1
			self._state.emitted_text = emitted_text
			boundary_event = SentenceBoundaryEvent(
				text=emitted_text,
				boundary_reason=boundary_reason,
				chunk_index=chunk_index,
				token_count=buffer_token_count,
				provider_name=token_event.provider_name,
				model_name=token_event.model_name,
				is_terminal=token_event.is_final and not remainder,
				timing=token_event.timing,
				interruption=token_event.interruption,
			)
			chunk_event = FinalizedResponseChunk(
				text=emitted_text,
				chunk_index=chunk_index,
				token_count=buffer_token_count,
				boundary_reason=boundary_reason,
				provider_name=token_event.provider_name,
				model_name=token_event.model_name,
				is_final=token_event.is_final and not remainder,
				timing=token_event.timing,
				interruption=token_event.interruption,
			)
			events.append(boundary_event)
			events.append(chunk_event)

			self._state.buffer_text = remainder
			self._state.buffer_token_count = len(remainder.split()) if remainder else 0
			if not remainder:
				break

		if token_event.is_final:
			events.extend(
				self.flush(
					provider_name=token_event.provider_name,
					model_name=token_event.model_name,
					timing=token_event.timing,
					interruption=token_event.interruption,
				)
			)

		return events

	def flush(
		self,
		*,
		provider_name: str,
		model_name: str | None = None,
		timing=None,
		interruption=None,
	) -> list[SentenceBoundaryEvent | FinalizedResponseChunk]:
		"""Force the buffered remainder out as a final chunk."""

		text = self._state.buffer_text.strip()
		if not text:
			self._state.buffer_text = ""
			self._state.buffer_token_count = 0
			return []

		token_count = self._state.buffer_token_count
		decision = self._stabilizer.should_emit(text, token_count=token_count, boundary_reason=SentenceBoundaryReason.FINAL, is_final=True)
		if not decision.should_emit:
			return []

		chunk_index = self._state.chunk_index
		self._state.chunk_index += 1
		self._state.buffer_text = ""
		self._state.buffer_token_count = 0
		boundary_event = SentenceBoundaryEvent(
			text=text,
			boundary_reason=SentenceBoundaryReason.FINAL,
			chunk_index=chunk_index,
			token_count=token_count,
			provider_name=provider_name,
			model_name=model_name,
			is_terminal=True,
			timing=timing,
			interruption=interruption,
		)
		chunk_event = FinalizedResponseChunk(
			text=text,
			chunk_index=chunk_index,
			token_count=token_count,
			boundary_reason=SentenceBoundaryReason.FINAL,
			provider_name=provider_name,
			model_name=model_name,
			is_final=True,
			timing=timing,
			interruption=interruption,
		)
		return [boundary_event, chunk_event]

	def _select_boundary(self, text: str, token_count: int) -> tuple[int, SentenceBoundaryReason] | None:
		if not text:
			return None

		for pattern, reason in (
			(_LINE_BOUNDARY_RE, SentenceBoundaryReason.LINE_BREAK),
			(_SENTENCE_BOUNDARY_RE, SentenceBoundaryReason.PUNCTUATION),
			(_CLAUSE_BOUNDARY_RE, SentenceBoundaryReason.CLAUSE),
		):
			matches = list(pattern.finditer(text))
			if not matches:
				continue
			boundary_index = matches[-1].end()
			if boundary_index <= 0:
				continue
			return boundary_index, reason

		if len(text) >= self._stabilizer.config.max_buffer_chars:
			last_space = text.rfind(" ")
			if last_space > 0 and token_count >= self._stabilizer.config.min_chunk_tokens:
				return last_space, SentenceBoundaryReason.MAX_BUFFER

		return None