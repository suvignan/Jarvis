"""Streaming provider contracts for realtime conversational generation.

Why this file exists
- Keep the voice runtime independent from any one LLM transport while still
  exposing a cancellation-safe async token stream.

Orchestration responsibility
- Define the minimal provider contract that the streamer can consume without
  knowing whether tokens come from Ollama or another local backend.

Conversational timing implications
- Providers are expected to yield incrementally so first-token latency can be
  measured and surfaced early.

Interruption implications
- The provider contract accepts a shared cancellation token so the streamer can
  stop generation without waiting for a whole response.

Semantic stability tradeoffs
- This layer deliberately avoids post-processing. It only transports token
  deltas and completion metadata.

Latency implications
- The protocol stays small so adapters can remain thin and easy to cancel.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from app.voice.coordination.primitives import CancellationToken

from .token_models import GenerationRequest, PartialTokenEvent


class StreamingLLMProvider(Protocol):
	"""Minimal contract for a cancellation-safe streaming generation provider."""

	provider_name: str
	default_model: str

	async def stream_tokens(
		self,
		request: GenerationRequest,
		*,
		cancellation_token: CancellationToken | None = None,
	) -> AsyncIterator[PartialTokenEvent]:
		...

	async def aclose(self) -> None:
		...


class GenerationProviderError(RuntimeError):
	"""Raised when a provider cannot produce a token stream."""