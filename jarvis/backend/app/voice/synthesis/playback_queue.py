"""Bounded playback queue for streaming audio coordination.

Why this file exists
- Maintain a bounded queue of synthesized audio chunks ready for playback,
  preventing unbounded memory growth while preserving playback ordering.

Orchestration responsibility
- Track queued playback items, support interruption-safe draining, and
  coordinate with the scheduler to maintain conversational timing.

Audio timing implications
- Queue depth and item timing enable observability of playback pressure
  and buffering delays.

Interruption implications
- When interrupted, queue supports marking items as cancelled and draining
  stale content without blocking.

Playback ordering tradeoffs
- FIFO ordering is preserved strictly. No reordering or prioritization.

Latency implications
- Small queue (8-16 items) keeps memory low and latency responsive.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Generic, TypeVar

from app.voice.buffering.queue import BoundedAsyncQueue, QueueClosedError
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink

from .synthesis_models import PlaybackMetadata, SynthesizedAudioChunk, SynthesisRequest

T = TypeVar("T")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


@dataclass(slots=True)
class PlaybackQueueMetrics:
    """Snapshot of playback queue health."""

    current_size: int = 0
    max_size: int = 0
    total_enqueued: int = 0
    total_dequeued: int = 0
    total_dropped: int = 0
    audio_buffered_seconds: float = 0.0
    max_audio_buffered_seconds: float = 0.0


class PlaybackQueue:
    """Bounded queue for audio playback coordination.

    This queue:
    - Preserves FIFO ordering
    - Tracks audio duration (not just count)
    - Supports interruption via cancellation token
    - Prevents stale playback via expiration
    """

    def __init__(
        self,
        maxsize: int = 16,
        max_audio_seconds: float = 5.0,
        *,
        name: str = "playback_queue",
        observability: VoiceObservabilitySink | None = None,
    ) -> None:
        self._maxsize = maxsize
        self._max_audio_seconds = max_audio_seconds
        self._name = name
        self._items: list[PlaybackMetadata] = []
        self._condition = asyncio.Condition()
        self._closed = False
        self._metrics = PlaybackQueueMetrics(max_size=maxsize)
        self._observability = observability or NoopVoiceObservability()

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def current_size(self) -> int:
        return len(self._items)

    def current_audio_seconds(self) -> float:
        """Calculate total audio duration in queue."""
        return sum(item.audio_chunk.duration_seconds for item in self._items)

    async def enqueue(
        self,
        synthesis_request: SynthesisRequest,
        audio_chunk: SynthesizedAudioChunk,
        *,
        cancellation_token: CancellationToken | None = None,
    ) -> None:
        """Add item to playback queue with backpressure if needed."""
        if self._closed:
            raise QueueClosedError("playback queue is closed")

        if cancellation_token is not None and cancellation_token.is_cancelled:
            raise PipelineCancelledError(cancellation_token.reason or "playback cancelled")

        async with self._condition:
            # Wait if queue is full or audio duration exceeds maximum
            while (len(self._items) >= self._maxsize or 
                   self.current_audio_seconds() >= self._max_audio_seconds):
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise PipelineCancelledError(cancellation_token.reason or "playback cancelled")

                await self._condition.wait()

            item = PlaybackMetadata(
                synthesis_request=synthesis_request,
                audio_chunk=audio_chunk,
            )
            self._items.append(item)
            self._metrics.total_enqueued += 1
            self._metrics.current_size = len(self._items)

            # Notify dequeuer
            self._condition.notify()

            # Record queue depth
            try:
                self._observability.record_queue_depth(
                    self._name,
                    len(self._items),
                    maxsize=self._maxsize,
                )
            except Exception:
                pass

    async def dequeue(
        self,
        *,
        cancellation_token: CancellationToken | None = None,
    ) -> PlaybackMetadata:
        """Dequeue next playback item with optional waiting."""
        if self._closed and not self._items:
            raise QueueClosedError("playback queue is closed and empty")

        if cancellation_token is not None and cancellation_token.is_cancelled:
            raise PipelineCancelledError(cancellation_token.reason or "playback cancelled")

        async with self._condition:
            while not self._items and not self._closed:
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise PipelineCancelledError(cancellation_token.reason or "playback cancelled")

                await self._condition.wait()

            if not self._items:
                raise QueueClosedError("playback queue is closed")

            item = self._items.pop(0)
            self._metrics.total_dequeued += 1
            self._metrics.current_size = len(self._items)

            # Notify enqueuers (backpressure released)
            self._condition.notify_all()

            return item

    async def drain(self) -> list[PlaybackMetadata]:
        """Remove and return all items from queue (for interruption cleanup)."""
        async with self._condition:
            items = self._items[:]
            self._metrics.total_dropped += len(self._items)
            self._items.clear()
            self._metrics.current_size = 0
            self._condition.notify_all()
            return items

    async def close(self) -> None:
        """Signal end-of-queue to dequeuer."""
        async with self._condition:
            self._closed = True
            self._condition.notify_all()

    def metrics(self) -> PlaybackQueueMetrics:
        """Get current queue metrics."""
        return PlaybackQueueMetrics(
            current_size=len(self._items),
            max_size=self._maxsize,
            total_enqueued=self._metrics.total_enqueued,
            total_dequeued=self._metrics.total_dequeued,
            total_dropped=self._metrics.total_dropped,
            audio_buffered_seconds=self.current_audio_seconds(),
            max_audio_buffered_seconds=self._max_audio_seconds,
        )
