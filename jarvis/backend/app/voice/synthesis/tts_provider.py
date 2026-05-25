"""Streaming provider contracts for realtime conversational synthesis.

Why this file exists
- Keep the voice runtime independent from any one TTS transport while still
  exposing a cancellation-safe async audio stream.

Orchestration responsibility
- Define the minimal provider contract that the synthesizer can consume without
  knowing whether audio comes from Piper or another local TTS backend.

Audio timing implications
- Providers are expected to yield incrementally so first-chunk latency can be
  measured and surfaced early.

Interruption implications
- The provider contract accepts a shared cancellation token so the synthesizer
  can stop generation without waiting for a full synthesis.

Playback ordering tradeoffs
- This layer deliberately avoids post-processing audio. It only transports
  audio chunks and completion metadata.

Latency implications
- The protocol stays small so adapters can remain thin and easy to cancel.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from app.voice.coordination.primitives import CancellationToken

from .synthesis_models import SynthesisRequest, SynthesizedAudioChunk


class StreamingTTSProvider(Protocol):
    """Minimal contract for a cancellation-safe streaming TTS provider."""

    provider_name: str
    default_model: str
    default_speaker_id: int

    async def synthesize_streaming(
        self,
        request: SynthesisRequest,
        *,
        cancellation_token: CancellationToken | None = None,
    ) -> AsyncIterator[SynthesizedAudioChunk]:
        """Stream audio chunks for a synthesis request.

        Args:
            request: Synthesis request with text and metadata
            cancellation_token: Optional token to stop synthesis

        Yields:
            SynthesizedAudioChunk for each piece of audio

        Raises:
            PipelineCancelledError: If cancellation_token signals stop
        """
        ...

    async def aclose(self) -> None:
        """Close and cleanup provider resources."""
        ...


class SynthesisProviderError(RuntimeError):
    """Raised when a provider cannot produce an audio stream."""
