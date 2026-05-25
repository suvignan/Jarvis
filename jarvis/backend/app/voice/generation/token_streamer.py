"""Token-stream orchestration for realtime conversational turns.

Why this file exists
- Own the end-to-end generation flow from a stable transcript trigger to
  partial token delivery and speakable chunk emission.

Orchestration responsibility
- Coordinate turn gating, provider streaming, bounded buffering, sentence
  segmentation, interruption propagation, and observability.

Conversational timing implications
- The streamer tracks first-token latency, chunk cadence, and total generation
  duration so low-latency behavior stays visible.

Interruption implications
- Cancellation is propagated through the shared token, the bounded queue, and
  the provider adapter to keep shutdown responsive.

Semantic stability tradeoffs
- The streamer emits tokens immediately but only releases chunks when the
  stabilizer says they are speakable enough.

Latency implications
- A bounded queue isolates the provider from the consumer without introducing
  unbounded buffering or a heavyweight state machine.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from collections.abc import AsyncIterator, Sequence

from app.ai.schemas.ai_response import AIChatMessage, AIRequestContext
from app.voice.buffering.queue import BoundedAsyncQueue, QueueClosedError
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError
from app.voice.coordination.scope import PipelineScope
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink

from .llm_provider import StreamingLLMProvider
from .response_stabilizer import ResponseStabilizer, ResponseStabilizerConfig
from .sentence_chunker import SentenceChunker
from .token_models import FinalizedResponseChunk, GenerationRequest, GenerationStreamItem, PartialTokenEvent, SentenceBoundaryEvent
from .turn_coordinator import TurnCoordinator


@dataclass(slots=True)
class TokenStreamerConfig:
	"""Tuning knobs for the bounded generation pipeline."""

	token_queue_size: int = 16
	min_chunk_chars: int = 16
	min_chunk_tokens: int = 3
	max_buffer_chars: int = 240
	require_final_transcript: bool = True
	allow_partial_transcript: bool = False


class TokenStreamer:
	"""Stream provider tokens and segment them into stable response chunks."""

	def __init__(
		self,
		provider: StreamingLLMProvider,
		*,
		chunker: SentenceChunker | None = None,
		turn_coordinator: TurnCoordinator | None = None,
		config: TokenStreamerConfig | None = None,
		observability_sink: VoiceObservabilitySink | None = None,
		name: str = "token_streamer",
	) -> None:
		self._provider = provider
		self._config = config or TokenStreamerConfig()
		stabilizer = ResponseStabilizer(
			config=ResponseStabilizerConfig(
				min_chunk_chars=self._config.min_chunk_chars,
				min_chunk_tokens=self._config.min_chunk_tokens,
				max_buffer_chars=self._config.max_buffer_chars,
			),
		)
		self._chunker = chunker or SentenceChunker(stabilizer=stabilizer)
		self._turn_coordinator = turn_coordinator or TurnCoordinator(
			require_final_transcript=self._config.require_final_transcript and not self._config.allow_partial_transcript,
		)
		self._sink = observability_sink or NoopVoiceObservability()
		self._name = name

	@property
	def name(self) -> str:
		return self._name

	@property
	def turn_coordinator(self) -> TurnCoordinator:
		return self._turn_coordinator

	@property
	def chunker(self) -> SentenceChunker:
		return self._chunker

	async def aclose(self) -> None:
		await self._provider.aclose()

	async def stream_from_transcript(
		self,
		transcript_text: str,
		*,
		messages: Sequence[AIChatMessage],
		request_context: AIRequestContext | None = None,
		conversation_id: str | None = None,
		turn_id: str | None = None,
		transcript_is_final: bool = True,
		stable_enough_to_generate: bool = True,
		interruption=None,
		cancellation_token: CancellationToken | None = None,
	) -> AsyncIterator[GenerationStreamItem]:
		request = GenerationRequest(
			messages=tuple(messages),
			request_context=request_context,
			conversation_id=conversation_id,
			turn_id=turn_id,
			transcript_text=transcript_text,
			transcript_is_final=transcript_is_final,
			stable_enough_to_generate=stable_enough_to_generate,
			interruption=interruption,
		)
		async for item in self.stream(request, cancellation_token=cancellation_token):
			yield item

	async def stream(
		self,
		request: GenerationRequest,
		*,
		cancellation_token: CancellationToken | None = None,
	) -> AsyncIterator[GenerationStreamItem]:
		decision = self._turn_coordinator.evaluate(request)
		if not decision.should_generate:
			return

		self._chunker.reset()
		self._turn_coordinator.begin_generation(request)
		started_at = monotonic_now()
		queue: BoundedAsyncQueue[PartialTokenEvent] = BoundedAsyncQueue(
			maxsize=self._config.token_queue_size,
			name=f"{self._name}.token_queue",
			observability=self._sink,
		)
		producer_task = asyncio.create_task(
			self._produce_tokens(queue, request, cancellation_token=cancellation_token),
			name=f"{self._name}.producer",
		)
		first_token_at: float | None = None
		first_chunk_at: float | None = None
		token_count = 0
		chunk_count = 0
		last_chunk_at = started_at

		async with PipelineScope(observability=self._sink, name=self._name) as scope:
			scope.register(queue, name="generation_token_queue")
			try:
				while True:
					if cancellation_token is not None and cancellation_token.is_cancelled:
						raise PipelineCancelledError(cancellation_token.reason or "generation cancelled")

					try:
						token_event = await queue.dequeue(cancellation_token=cancellation_token)
					except QueueClosedError:
						break

					token_count += 1
					if token_event.token and first_token_at is None:
						first_token_at = monotonic_now()
						try:
							self._sink.record_generation_timing(
								self._name,
								monotonic_now() - started_at,
								first_token_latency_seconds=first_token_at - started_at,
								chunk_count=chunk_count,
								pipeline_id=request.request_context.request_id if request.request_context else None,
								stage_name="first_token",
							)
						except Exception:
							pass

					yield token_event

					chunk_events = self._chunker.process_token(token_event)
					for chunk_event in chunk_events:
						chunk_count += 1
						chunk_now = monotonic_now()
						if first_chunk_at is None:
							first_chunk_at = chunk_now
						try:
							self._sink.record_sentence_cadence(
								self._chunker.name,
								chunk_now - last_chunk_at,
								chunk_index=chunk_event.chunk_index,
								buffer_size=len(chunk_event.text),
								boundary_reason=chunk_event.boundary_reason.value,
								pipeline_id=request.request_context.request_id if request.request_context else None,
							)
							self._sink.record_latency(
								"llm.chunk_emission",
								chunk_now - started_at,
								pipeline_id=request.request_context.request_id if request.request_context else None,
								stage_name=self._chunker.name,
							)
						except Exception:
							pass
						last_chunk_at = chunk_now
						yield chunk_event

					if token_event.is_final:
						break

				await producer_task
			except PipelineCancelledError as exc:
				self._turn_coordinator.mark_interrupted(request.interruption)
				try:
					self._sink.record_interruption_timing(
						self._name,
						monotonic_now() - started_at,
						reason=str(exc),
						pipeline_id=request.request_context.request_id if request.request_context else None,
					)
				except Exception:
					pass
				raise
			finally:
				if not producer_task.done():
					producer_task.cancel()
				with suppress(asyncio.CancelledError):
					await producer_task

				elapsed = max(0.0, monotonic_now() - started_at)
				if request.interruption is not None and request.interruption.cancelled_at_seconds is None and (cancellation_token is not None and cancellation_token.is_cancelled):
					request.interruption.cancelled_at_seconds = monotonic_now()
				try:
					self._sink.record_generation_timing(
						self._name,
						elapsed,
						first_token_latency_seconds=None if first_token_at is None else first_token_at - started_at,
						chunk_count=chunk_count,
						pipeline_id=request.request_context.request_id if request.request_context else None,
						stage_name="generation_complete",
					)
					if elapsed > 0.0:
						self._sink.record_generation_throughput(
							self._name,
							tokens_per_second=token_count / elapsed,
							chars_per_second=len(request.transcript_text) / elapsed if request.transcript_text else None,
							chunk_count=chunk_count,
							pipeline_id=request.request_context.request_id if request.request_context else None,
						)
					if first_chunk_at is not None:
						self._sink.record_latency(
							"llm.first_chunk_latency",
							first_chunk_at - started_at,
							pipeline_id=request.request_context.request_id if request.request_context else None,
							stage_name=self._chunker.name,
						)
				except Exception:
					pass
				self._turn_coordinator.complete_generation()

	async def _produce_tokens(
		self,
		queue: BoundedAsyncQueue[PartialTokenEvent],
		request: GenerationRequest,
		*,
		cancellation_token: CancellationToken | None,
	) -> None:
		try:
			async for token_event in self._provider.stream_tokens(request, cancellation_token=cancellation_token):
				if cancellation_token is not None and cancellation_token.is_cancelled:
					raise PipelineCancelledError(cancellation_token.reason or "generation cancelled")
				await queue.enqueue(token_event, cancellation_token=cancellation_token)
		finally:
			await queue.close()