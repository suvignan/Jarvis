"""Ollama-backed streaming provider for the voice generation runtime.

Why this file exists
- Wrap the existing AI Ollama transport in a voice-oriented token stream so
  the generation pipeline can stay focused on orchestration rather than wire
  details.

Orchestration responsibility
- Translate raw Ollama stream payloads into typed token events and propagate
  cancellation promptly.

Conversational timing implications
- The adapter records generation timing at the provider boundary so first-token
  and completion timing stay visible.

Interruption implications
- A shared cancellation token short-circuits the async stream and allows the
  underlying provider to shut down its worker task group cleanly.

Semantic stability tradeoffs
- The adapter does not reshape or stabilize text; it only normalizes transport
  output into the generation event vocabulary.

Latency implications
- The wrapper is intentionally thin so it does not add meaningful delay on top
  of the provider's own streaming cadence.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.ai.providers.ollama_provider import OllamaProvider
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError

from .llm_provider import StreamingLLMProvider
from .token_models import GenerationRequest, GenerationTiming, PartialTokenEvent


class OllamaStreamingProvider(StreamingLLMProvider):
	"""Adapt the existing Ollama provider into the generation token stream."""

	provider_name = "ollama"

	def __init__(self, provider: OllamaProvider, *, name: str = "ollama_streaming_provider") -> None:
		self._provider = provider
		self._name = name

	@property
	def default_model(self) -> str:
		return self._provider.default_model

	async def stream_tokens(
		self,
		request: GenerationRequest,
		*,
		cancellation_token: CancellationToken | None = None,
	) -> AsyncIterator[PartialTokenEvent]:
		started_at = monotonic_now()
		first_token_at: float | None = None
		accumulated_text = ""
		async for raw_chunk in self._provider.stream(request.messages, request_context=request.request_context):
			if cancellation_token is not None and cancellation_token.is_cancelled:
				raise PipelineCancelledError(cancellation_token.reason or "generation cancelled")

			delta = str(raw_chunk.get("delta", ""))
			accumulated_text = str(raw_chunk.get("accumulated_text", accumulated_text + delta))
			done = bool(raw_chunk.get("done"))
			if delta and first_token_at is None:
				first_token_at = monotonic_now()

			model_name = str(
				request.request_context.model
				if request.request_context and request.request_context.model
				else raw_chunk.get("model") or self.default_model
			)
			timing = GenerationTiming(
				generation_started_at=started_at,
				first_token_at=first_token_at,
				last_token_at=monotonic_now(),
				token_count=int(raw_chunk.get("chunk_index", 0)) + (1 if delta else 0),
				response_char_count=len(accumulated_text),
			)
			yield PartialTokenEvent(
				token=delta,
				token_index=int(raw_chunk.get("chunk_index", 0)),
				accumulated_text=accumulated_text,
				provider_name=self.provider_name,
				model_name=model_name,
				is_final=done,
				finish_reason=raw_chunk.get("finish_reason"),
				timing=timing,
				interruption=request.interruption,
			)
			if done:
				break

	async def aclose(self) -> None:
		await self._provider.aclose()