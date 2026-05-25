"""Streaming STT provider contract.

Why this file exists
- Define the provider boundary between the realtime STT orchestrator and any
  concrete decoder implementation such as Whisper.cpp.

Orchestration responsibility
- Let the transcriber request partial or final decodes from a rolling window
  without caring how a provider executes that work.

Realtime implications
- Providers must support incremental decode calls and cooperatively respect
  cancellation so the transcriber can keep shutdown responsive.

Stability tradeoffs
- Providers can be swapped later without disturbing transcript stabilization.

Cancellation behavior
- Provider implementations should check cancellation before starting decode
  work and should stop scheduling new work once cancelled.

Latency implications
- The contract keeps provider work asynchronous so the event loop stays free.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.voice.coordination.primitives import CancellationToken

from .transcript_models import TranscriptHypothesis
from .transcript_window import RollingTranscriptionWindow


@runtime_checkable
class StreamingSTTProvider(Protocol):
    """Async provider that decodes a rolling transcription window."""

    provider_name: str

    async def decode_window(
        self,
        window: RollingTranscriptionWindow,
        *,
        final: bool = False,
        cancellation_token: CancellationToken | None = None,
    ) -> TranscriptHypothesis:
        ...

    async def aclose(self) -> None:
        ...


class StreamingSTTProviderError(RuntimeError):
    """Raised when a streaming STT provider cannot decode a window."""
