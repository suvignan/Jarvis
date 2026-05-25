"""Providers for live or simulated microphone audio."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Protocol

from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError


class AudioInputProvider(Protocol):
	async def stream(self, *, cancellation_token: CancellationToken | None = None) -> AsyncIterator[RawAudioChunk]:
		...

	async def aclose(self) -> None:
		...


class NoopAudioInputProvider:
	async def stream(self, *, cancellation_token: CancellationToken | None = None) -> AsyncIterator[RawAudioChunk]:
		if cancellation_token is not None and cancellation_token.is_cancelled:
			raise PipelineCancelledError(cancellation_token.reason or "audio input cancelled")
		if False:
			yield RawAudioChunk.create(samples=b"", sample_rate=16000, num_channels=1, duration=0.0, sequence_index=0)

	async def aclose(self) -> None:
		return None


@dataclass(slots=True)
class SimulatedAudioInputProvider:
	"""Deterministic provider used by tests and diagnostics."""

	chunks: Iterable[RawAudioChunk] | AsyncIterable[RawAudioChunk]
	delay_seconds: float = 0.0
	name: str = "simulated_audio_input"

	async def stream(self, *, cancellation_token: CancellationToken | None = None) -> AsyncIterator[RawAudioChunk]:
		if hasattr(self.chunks, "__aiter__"):
			async for chunk in self.chunks:  # type: ignore[union-attr]
				if cancellation_token is not None and cancellation_token.is_cancelled:
					raise PipelineCancelledError(cancellation_token.reason or "audio input cancelled")
				if self.delay_seconds > 0:
					await asyncio.sleep(self.delay_seconds)
				yield chunk
			return

		for chunk in self.chunks:
			if cancellation_token is not None and cancellation_token.is_cancelled:
				raise PipelineCancelledError(cancellation_token.reason or "audio input cancelled")
			if self.delay_seconds > 0:
				await asyncio.sleep(self.delay_seconds)
			yield chunk

	async def aclose(self) -> None:
		return None
