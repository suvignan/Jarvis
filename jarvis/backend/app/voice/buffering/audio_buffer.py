"""Rolling audio buffer implementation.

Why this file exists
- Provide a bounded, interruption-safe rolling buffer optimized for
  realtime streaming of recent audio. The buffer exposes async-friendly
  append semantics and observability hooks.

Architectural responsibility
- Keep a short-history window of `RawAudioChunk` objects.
- Enforce bounds either by duration or by chunk count.
- Offer synchronous snapshots and an async append API for blocking
  producer behavior.

Realtime considerations
- Favor monotonic time for duration accounting.
- Provide efficient O(1) append/pop from both ends using deque.

Cancellation/latency
- `append_async` accepts a CancellationToken and will return promptly
  if cancelled. Observability hooks are called on drops and state changes.
"""
from __future__ import annotations

from collections import deque
from typing import Deque, List, Optional
import asyncio

from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.buffering.overflow import OverflowStrategy
from app.voice.buffering.timing import monotonic_now


class BufferFull(Exception):
    pass


class RollingAudioBuffer:
    def __init__(
        self,
        max_duration_seconds: float = 5.0,
        max_chunks: Optional[int] = None,
        overflow_strategy: OverflowStrategy = OverflowStrategy.DROP_OLDEST,
        name: str = "audio_buffer",
        observability_sink=None,
    ) -> None:
        self._chunks: Deque[RawAudioChunk] = deque()
        self._total_duration: float = 0.0
        self._max_duration_seconds = max_duration_seconds
        self._max_chunks = max_chunks
        self._overflow_strategy = overflow_strategy
        self._name = name
        self._closed = False
        self._sink = observability_sink
        self._not_empty = asyncio.Condition()
        self._not_full = asyncio.Condition()

    def _emit(self, name: str, **data) -> None:
        sink = self._sink
        if sink is None:
            return
        try:
            if name == "buffer_state" and hasattr(sink, "record_buffer_state"):
                sink.record_buffer_state(
                    self._name,
                    data.get("size", len(self._chunks)),
                    data.get("buffered_duration_seconds", self._total_duration),
                    maxsize=self._max_chunks,
                    max_duration_seconds=self._max_duration_seconds,
                )
            elif name == "overflow" and hasattr(sink, "record_overflow_event"):
                sink.record_overflow_event(
                    self._name,
                    strategy=self._overflow_strategy.value,
                    dropped_count=int(data.get("dropped_count", 0)),
                    buffered_duration_seconds=data.get("buffered_duration_seconds", self._total_duration),
                    size=data.get("size", len(self._chunks)),
                    reason=data.get("reason"),
                )
            elif name == "dropped" and hasattr(sink, "record_dropped_chunks"):
                sink.record_dropped_chunks(self._name, int(data.get("count", 1)), reason=data.get("reason"))
            elif name == "latency" and hasattr(sink, "record_latency"):
                sink.record_latency(data.get("metric", name), float(data.get("duration_seconds", 0.0)), stage_name=self._name)
        except Exception:
            pass

    def _enforce_bounds_on_append(self, chunk: RawAudioChunk) -> List[RawAudioChunk]:
        """Apply overflow strategy. Return list of dropped chunks (may be empty)."""
        dropped: List[RawAudioChunk] = []
        # drop by duration
        while (
            (self._max_chunks is not None and len(self._chunks) >= self._max_chunks)
            or (self._total_duration + chunk.duration > self._max_duration_seconds)
        ):
            if self._overflow_strategy == OverflowStrategy.DROP_OLDEST:
                dropped_chunk = self._chunks.popleft()
                self._total_duration -= dropped_chunk.duration
                dropped.append(dropped_chunk)
            elif self._overflow_strategy == OverflowStrategy.DROP_NEWEST:
                # prefer keeping oldest: drop incoming chunk entirely
                dropped.append(chunk)
                return dropped
            elif self._overflow_strategy == OverflowStrategy.BLOCK_PRODUCER:
                # caller should await space via append_async; here we raise
                raise BufferFull("Buffer full; producer should block")
            else:  # GRACEFUL_DEGRADE
                # drop oldest as a fallback but mark it degraded
                if not self._chunks:
                    dropped.append(chunk)
                    return dropped
                dropped_chunk = self._chunks.popleft()
                self._total_duration -= dropped_chunk.duration
                dropped.append(dropped_chunk)

        return dropped

    async def append_async(self, chunk: RawAudioChunk, cancellation_token=None) -> None:
        """Append a chunk with overflow logic.

        If strategy is BLOCK_PRODUCER this method will wait until space frees.
        The optional cancellation_token is used to abort waiting.
        """
        if self._closed:
            return
        append_start = monotonic_now()
        # optimistic fast path
        try:
            dropped = self._enforce_bounds_on_append(chunk)
        except BufferFull:
            # block until space frees or cancelled
            if cancellation_token is not None and getattr(cancellation_token, "is_cancelled", lambda: False)():
                return
            async with self._not_full:
                while True:
                    if self._closed:
                        return
                    if cancellation_token is not None and getattr(cancellation_token, "is_cancelled", lambda: False)():
                        return
                    try:
                        dropped = self._enforce_bounds_on_append(chunk)
                        break
                    except BufferFull:
                        await self._not_full.wait()

        else:
            # dropped list computed by enforcement
            if dropped:
                self._emit("dropped", count=len(dropped), reason=self._overflow_strategy.value)
                self._emit("overflow", dropped_count=len(dropped), reason=self._overflow_strategy.value)

        # if incoming chunk was dropped by DROP_NEWEST
        if any(getattr(c, "id", None) == getattr(chunk, "id", None) for c in dropped):
            self._emit("dropped", count=1, reason="drop_newest")
            return

        # append and update duration
        self._chunks.append(chunk)
        self._total_duration += chunk.duration
        self._emit("buffer_state", size=len(self._chunks), buffered_duration_seconds=self._total_duration)
        self._emit("latency", metric="buffer.append", duration_seconds=monotonic_now() - append_start)

        # notify any waiters
        async with self._not_empty:
            self._not_empty.notify_all()

    async def drain(self, max_chunks: Optional[int] = None, cancellation_token=None) -> List[RawAudioChunk]:
        """Remove up to `max_chunks` (or all) chunks and return them.

        This is cancellation-safe in that callers can abort waiting; callers
        should handle cancellation externally.
        """
        result: List[RawAudioChunk] = []
        drain_start = monotonic_now()
        async with self._not_empty:
            while not self._chunks:
                if self._closed:
                    return result
                if cancellation_token is not None and getattr(cancellation_token, "is_cancelled", lambda: False)():
                    return result
                await self._not_empty.wait()
            while self._chunks and (max_chunks is None or len(result) < max_chunks):
                c = self._chunks.popleft()
                result.append(c)
                self._total_duration -= c.duration

        # notify producers waiting for space
        async with self._not_full:
            self._not_full.notify_all()

        self._emit("buffer_state", size=len(self._chunks), buffered_duration_seconds=self._total_duration)
        self._emit("latency", metric="buffer.drain", duration_seconds=monotonic_now() - drain_start)
        return result

    async def flush(self) -> List[RawAudioChunk]:
        """Drain all currently buffered chunks.

        This is used during shutdown to hand off or discard the remaining audio
        window deterministically.
        """

        return await self.drain(max_chunks=None)

    def snapshot(self) -> List[RawAudioChunk]:
        """Return a shallow copy of current chunks (synchronous)."""
        return list(self._chunks)

    def clear(self) -> None:
        """Clear buffer immediately (synchronous)."""
        count = len(self._chunks)
        self._chunks.clear()
        self._total_duration = 0.0
        self._emit("buffer_state", size=0, buffered_duration_seconds=0.0)
        self._emit("dropped", count=count, reason="clear")

    async def close(self) -> None:
        self._closed = True
        async with self._not_empty:
            self._not_empty.notify_all()
        async with self._not_full:
            self._not_full.notify_all()

    async def aclose(self) -> None:
        await self.close()
        self.clear()

    @property
    def buffered_duration(self) -> float:
        return self._total_duration

    @property
    def size(self) -> int:
        return len(self._chunks)

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def name(self) -> str:
        return self._name

    @property
    def max_chunks(self) -> Optional[int]:
        return self._max_chunks

    @property
    def max_duration_seconds(self) -> float:
        return self._max_duration_seconds
