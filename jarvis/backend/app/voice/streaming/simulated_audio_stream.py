"""Simulated realtime audio producer for Phase 3B.2.

Why this file exists
- Provide a local, cancellable producer that emits `RawAudioChunk` objects at
  configured realtime intervals to validate buffering and flow-control.

Architectural responsibility
- Drive a `BoundedAsyncQueue` (existing infrastructure) with regularly timed
  chunks. Measure enqueue latency and emit observability events.

Realtime considerations
- Use monotonic scheduling to keep steady timing; account for work time to
  prevent drift. Sleep uses precise intervals computed from monotonic clock.

Cancellation/latency
- Respect a provided `CancellationToken` (or TaskCoordinator) and stop
  immediately when cancelled. Emit final observability event on stop.
"""
from __future__ import annotations

import asyncio
import math
from typing import Optional

from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.buffering.timing import monotonic_now, schedule_next

try:
    # BoundedAsyncQueue lives in the project (reused)
    from app.voice.buffering.queue import BoundedAsyncQueue
except Exception:
    BoundedAsyncQueue = None  # type: ignore


class SimulatedAudioProducer:
    def __init__(
        self,
        out_queue: "BoundedAsyncQueue",
        chunk_duration_s: float = 0.02,
        sample_rate: int = 16000,
        num_channels: int = 1,
        bytes_per_sample: int = 2,
        name: str = "simulated_audio_producer",
        observability_sink=None,
    ) -> None:
        self._out = out_queue
        self._chunk_dur = float(chunk_duration_s)
        self._sample_rate = sample_rate
        self._num_channels = num_channels
        self._bps = bytes_per_sample
        self._sequence = 0
        self._name = name
        self._sink = observability_sink
        self._task: Optional[asyncio.Task] = None
        self._stopped = asyncio.Event()

    def _emit(self, name: str, **data) -> None:
        sink = self._sink
        if sink is None:
            return
        try:
            if name == "latency" and hasattr(sink, "record_latency"):
                sink.record_latency(data.get("metric", name), float(data.get("duration_seconds", 0.0)), stage_name=self._name)
            elif name == "drift" and hasattr(sink, "record_latency"):
                sink.record_latency("producer.drift", float(data.get("duration_seconds", 0.0)), stage_name=self._name)
            elif name == "interrupted" and hasattr(sink, "record_interruption_timing"):
                sink.record_interruption_timing(self._name, float(data.get("duration_seconds", 0.0)), reason=data.get("reason"))
            elif name == "queue_depth" and hasattr(sink, "record_queue_depth"):
                sink.record_queue_depth("audio_queue", int(data.get("size", 0)), maxsize=data.get("maxsize"))
        except Exception:
            pass

    def start(self, loop: Optional[asyncio.AbstractEventLoop] = None) -> asyncio.Task:
        """Start producer in background and return the task."""
        if self._task is None or self._task.done():
            loop = loop or asyncio.get_event_loop()
            self._task = loop.create_task(self._run())
        return self._task

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._stopped.set()

    async def _run(self) -> None:
        """Produce chunks at steady intervals until cancelled."""
        next_time = monotonic_now()
        bytes_per_chunk = int(math.ceil(self._sample_rate * self._chunk_dur * self._num_channels * self._bps))

        try:
            while True:
                now = monotonic_now()
                # create payload of zeros (simulated PCM)
                payload = bytes(bytes_per_chunk)
                chunk = RawAudioChunk.create(
                    samples=payload,
                    sample_rate=self._sample_rate,
                    num_channels=self._num_channels,
                    duration=self._chunk_dur,
                    sequence_index=self._sequence,
                )
                self._sequence += 1

                enqueue_start = monotonic_now()
                # best-effort: use out_queue.enqueue if available else put
                try:
                    if hasattr(self._out, "enqueue"):
                        await self._out.enqueue(chunk)
                    else:
                        await self._out.put(chunk)
                    enqueue_end = monotonic_now()
                    self._emit("latency", metric="enqueue", duration_seconds=enqueue_end - enqueue_start)
                    self._emit("queue_depth", size=getattr(self._out, "current_size", 0), maxsize=getattr(self._out, "maxsize", None))
                except asyncio.CancelledError:
                    self._emit("interrupted", duration_seconds=monotonic_now() - now, reason="cancelled")
                    raise
                except Exception as ex:
                    # report and continue producing (best-effort)
                    self._emit("latency", metric="enqueue.error", duration_seconds=0.0)

                # schedule next using monotonic to avoid drift
                next_time = schedule_next(next_time, self._chunk_dur)
                sleep_for = max(0.0, next_time - monotonic_now())
                drift = monotonic_now() - next_time
                if drift > 0:
                    self._emit("drift", duration_seconds=drift)
                try:
                    await asyncio.sleep(sleep_for)
                except asyncio.CancelledError:
                    self._emit("interrupted", duration_seconds=monotonic_now() - now, reason="cancelled_during_sleep")
                    raise

        finally:
            self._emit("producer_stopped", last_sequence=self._sequence)
