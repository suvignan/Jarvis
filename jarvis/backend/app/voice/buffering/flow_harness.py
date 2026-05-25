"""Realtime flow validation harness for Phase 3B.2.

Why this file exists
- Provide a lightweight, local stress harness that exercises the realtime
  pipeline before microphone or STT integration exists.

Architectural responsibility
- Simulate producer -> bounded queue -> rolling buffer -> consumer drain.
- Capture queue depth, buffered duration, overflow, drift, lag, and shutdown
  timing using the existing observability sink.

Realtime considerations
- Uses steady monotonic scheduling and explicit task cancellation to make
  timing behavior visible under imbalance.

Tradeoffs
- Producer faster than consumer increases latency and overflow pressure.
- Blocking strategies preserve data but accumulate delay.
- Drop strategies keep latency lower but sacrifice completeness.

Cancellation behavior
- Every long-lived task checks the shared cancellation token through queue
  and buffer operations and exits promptly when shutdown begins.
"""
from __future__ import annotations

from dataclasses import dataclass
import asyncio
from typing import Sequence

from app.voice.buffering.audio_buffer import RollingAudioBuffer
from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.buffering.overflow import OverflowStrategy
from app.voice.buffering.timing import monotonic_now
from app.voice.buffering.queue import BoundedAsyncQueue, QueueOverflowStrategy
from app.voice.coordination.primitives import PipelineCancelledError, TaskCoordinator
from app.voice.coordination.scope import PipelineScope
from app.voice.observability.bootstrap import get_default_sink
from app.voice.observability.interfaces import VoiceObservabilitySink


@dataclass(slots=True)
class FlowScenario:
    """Configuration for one validation run."""

    name: str
    run_seconds: float = 1.0
    producer_interval_seconds: float = 0.02
    consumer_interval_seconds: float = 0.02
    consumer_processing_seconds: float = 0.0
    consumer_batch_size: int = 1
    queue_maxsize: int = 16
    queue_overflow_strategy: QueueOverflowStrategy = QueueOverflowStrategy.BLOCK
    buffer_max_duration_seconds: float = 1.0
    buffer_max_chunks: int | None = 32
    buffer_overflow_strategy: OverflowStrategy = OverflowStrategy.DROP_OLDEST
    burst_start_seconds: float | None = None
    burst_duration_seconds: float = 0.0
    burst_multiplier: float = 0.25
    cancel_after_seconds: float | None = None


@dataclass(slots=True)
class FlowHarnessMetrics:
    produced_chunks: int = 0
    queue_dequeued_chunks: int = 0
    buffer_drained_chunks: int = 0
    queue_enqueue_latency_seconds: float = 0.0
    queue_dequeue_latency_seconds: float = 0.0
    buffer_append_latency_seconds: float = 0.0
    buffer_drain_latency_seconds: float = 0.0
    producer_drift_seconds_total: float = 0.0
    producer_drift_seconds_max: float = 0.0
    consumer_lag_seconds_total: float = 0.0
    consumer_lag_seconds_max: float = 0.0
    dropped_chunks: int = 0
    overflow_events: int = 0
    queue_depth_max: int = 0
    buffered_duration_max_seconds: float = 0.0
    cancellation_requested_at: float | None = None
    shutdown_completed_at: float | None = None


@dataclass(slots=True)
class FlowHarnessReport:
    scenario: str
    metrics: FlowHarnessMetrics
    final_queue_depth: int
    final_buffer_depth: int
    final_buffer_duration_seconds: float
    shutdown_seconds: float


class _FlowObservabilityProxy:
    """Local aggregation layer that forwards to the shared observability sink."""

    def __init__(self, sink: VoiceObservabilitySink | None, metrics: FlowHarnessMetrics) -> None:
        self._sink = sink or get_default_sink()
        self._metrics = metrics

    def record_queue_depth(self, queue_name: str, size: int, *, maxsize: int | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        self._metrics.queue_depth_max = max(self._metrics.queue_depth_max, size)
        if self._sink is not None:
            self._sink.record_queue_depth(queue_name, size, maxsize=maxsize, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_buffer_state(self, buffer_name: str, size: int, buffered_duration_seconds: float, *, maxsize: int | None = None, max_duration_seconds: float | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        self._metrics.buffered_duration_max_seconds = max(self._metrics.buffered_duration_max_seconds, buffered_duration_seconds)
        if self._sink is not None:
            self._sink.record_buffer_state(buffer_name, size, buffered_duration_seconds, maxsize=maxsize, max_duration_seconds=max_duration_seconds, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_latency(self, name: str, duration_seconds: float, *, trace_id: str | None = None, pipeline_id: str | None = None, stage_name: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_latency(name, duration_seconds, trace_id=trace_id, pipeline_id=pipeline_id, stage_name=stage_name)

    def record_dropped_chunks(self, stage_name: str, count: int = 1, *, reason: str | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        self._metrics.dropped_chunks += int(count)
        if self._sink is not None:
            self._sink.record_dropped_chunks(stage_name, count, reason=reason, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_overflow_event(self, stage_name: str, *, strategy: str, dropped_count: int, buffered_duration_seconds: float | None = None, size: int | None = None, reason: str | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        self._metrics.overflow_events += 1
        if self._sink is not None:
            self._sink.record_overflow_event(
                stage_name,
                strategy=strategy,
                dropped_count=dropped_count,
                buffered_duration_seconds=buffered_duration_seconds,
                size=size,
                reason=reason,
                trace_id=trace_id,
                pipeline_id=pipeline_id,
            )

    def record_interruption_timing(self, interruption_name: str, duration_seconds: float, *, reason: str | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_interruption_timing(interruption_name, duration_seconds, reason=reason, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_pipeline_timing(self, pipeline_id: str, state, duration_seconds: float, *, trace_id: str | None = None, stage_name: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_pipeline_timing(pipeline_id, state, duration_seconds, trace_id=trace_id, stage_name=stage_name)


class RealtimeFlowHarness:
    """Run one streaming scenario and collect latency/overflow results."""

    def __init__(self, scenario: FlowScenario, *, observability_sink: VoiceObservabilitySink | None = None) -> None:
        self._scenario = scenario
        self._sink = observability_sink or get_default_sink()
        self._metrics = FlowHarnessMetrics()
        self._observability = _FlowObservabilityProxy(self._sink, self._metrics)

    @property
    def metrics(self) -> FlowHarnessMetrics:
        return self._metrics

    async def run(self) -> FlowHarnessReport:
        coordinator = TaskCoordinator()
        coordinator.set_observability(self._observability)
        scope = PipelineScope(coordinator=coordinator, observability=self._observability, name=self._scenario.name)

        queue = BoundedAsyncQueue[RawAudioChunk](
            maxsize=self._scenario.queue_maxsize,
            overflow_strategy=self._scenario.queue_overflow_strategy,
            name=f"{self._scenario.name}.queue",
            observability=self._observability,
        )
        buffer = RollingAudioBuffer(
            max_duration_seconds=self._scenario.buffer_max_duration_seconds,
            max_chunks=self._scenario.buffer_max_chunks,
            overflow_strategy=self._scenario.buffer_overflow_strategy,
            name=f"{self._scenario.name}.buffer",
            observability_sink=self._observability,
        )

        scope.register(queue, name="audio_queue")
        scope.register(buffer, name="rolling_buffer")

        started_at = monotonic_now()
        token = coordinator.token
        shutdown_seconds = 0.0

        async def producer_task() -> None:
            await self._run_producer(queue, started_at, token)

        async def feeder_task() -> None:
            await self._run_queue_feeder(queue, buffer, token)

        async def consumer_task() -> None:
            await self._run_buffer_consumer(buffer, token)

        async def timed_cancel_task() -> None:
            cancel_after = self._scenario.cancel_after_seconds
            if cancel_after is None:
                return
            await asyncio.sleep(max(0.0, cancel_after))
            self._metrics.cancellation_requested_at = monotonic_now() - started_at
            coordinator.cancel_all(reason=f"scenario cancel: {self._scenario.name}")

        scope.create_task(producer_task(), name=f"{self._scenario.name}.producer")
        scope.create_task(feeder_task(), name=f"{self._scenario.name}.feeder")
        scope.create_task(consumer_task(), name=f"{self._scenario.name}.consumer")
        if self._scenario.cancel_after_seconds is not None:
            scope.create_task(timed_cancel_task(), name=f"{self._scenario.name}.cancel_timer")

        try:
            await asyncio.sleep(max(0.0, self._scenario.run_seconds))
        finally:
            if self._metrics.cancellation_requested_at is None:
                coordinator.cancel_all(reason=f"scenario end: {self._scenario.name}")

            shutdown_start = monotonic_now()
            await scope.shutdown(reason=self._scenario.name, timeout_seconds=2.0)
            self._metrics.shutdown_completed_at = monotonic_now() - started_at
            shutdown_seconds = monotonic_now() - shutdown_start

        final_buffer_snapshot = buffer.snapshot()
        return FlowHarnessReport(
            scenario=self._scenario.name,
            metrics=self._metrics,
            final_queue_depth=len(queue),
            final_buffer_depth=len(final_buffer_snapshot),
            final_buffer_duration_seconds=buffer.buffered_duration,
            shutdown_seconds=shutdown_seconds,
        )

    async def _run_producer(self, queue: BoundedAsyncQueue[RawAudioChunk], started_at: float, token) -> None:
        base_interval = max(0.001, self._scenario.producer_interval_seconds)
        next_emit = monotonic_now()

        while not token.is_cancelled:
            elapsed = monotonic_now() - started_at
            current_interval = base_interval
            if self._scenario.burst_start_seconds is not None:
                in_burst = self._scenario.burst_start_seconds <= elapsed < (self._scenario.burst_start_seconds + self._scenario.burst_duration_seconds)
                if in_burst:
                    current_interval = max(0.001, base_interval * self._scenario.burst_multiplier)

            payload = bytes(int(16000 * current_interval * 2))
            chunk = RawAudioChunk.create(
                samples=payload,
                sample_rate=16000,
                num_channels=1,
                duration=current_interval,
                sequence_index=self._metrics.produced_chunks,
            )

            produce_start = monotonic_now()
            drift = max(0.0, produce_start - next_emit)
            self._metrics.producer_drift_seconds_total += drift
            self._metrics.producer_drift_seconds_max = max(self._metrics.producer_drift_seconds_max, drift)
            self._observability.record_latency("producer.drift", drift, stage_name=self._scenario.name)

            enqueue_start = monotonic_now()
            try:
                await queue.enqueue(chunk, cancellation_token=token)
            except PipelineCancelledError:
                break
            enqueue_latency = monotonic_now() - enqueue_start
            self._metrics.queue_enqueue_latency_seconds += enqueue_latency
            self._observability.record_latency("queue.enqueue", enqueue_latency, stage_name=self._scenario.name)
            self._metrics.produced_chunks += 1
            self._metrics.queue_depth_max = max(self._metrics.queue_depth_max, queue.current_size)

            next_emit = next_emit + current_interval
            sleep_for = max(0.0, next_emit - monotonic_now())
            if sleep_for > 0:
                try:
                    await asyncio.sleep(sleep_for)
                except asyncio.CancelledError:
                    break
            elif token.is_cancelled:
                break

    async def _run_queue_feeder(self, queue: BoundedAsyncQueue[RawAudioChunk], buffer: RollingAudioBuffer, token) -> None:
        while True:
            try:
                dequeue_start = monotonic_now()
                chunk = await queue.dequeue(cancellation_token=token)
                dequeue_latency = monotonic_now() - dequeue_start
                self._metrics.queue_dequeue_latency_seconds += dequeue_latency
                self._metrics.queue_dequeued_chunks += 1
                self._observability.record_latency("queue.dequeue", dequeue_latency, stage_name=self._scenario.name)
                self._metrics.queue_depth_max = max(self._metrics.queue_depth_max, queue.current_size)

                append_start = monotonic_now()
                await buffer.append_async(chunk, cancellation_token=token)
                append_latency = monotonic_now() - append_start
                self._metrics.buffer_append_latency_seconds += append_latency
                self._observability.record_latency("buffer.append", append_latency, stage_name=self._scenario.name)
                self._metrics.buffered_duration_max_seconds = max(self._metrics.buffered_duration_max_seconds, buffer.buffered_duration)
                self._observability.record_buffer_state(buffer.name, buffer.size, buffer.buffered_duration, maxsize=buffer.max_chunks, max_duration_seconds=buffer.max_duration_seconds)
            except PipelineCancelledError:
                break
            except asyncio.CancelledError:
                break

    async def _run_buffer_consumer(self, buffer: RollingAudioBuffer, token) -> None:
        interval = max(0.001, self._scenario.consumer_interval_seconds)
        processing_delay = max(0.0, self._scenario.consumer_processing_seconds)
        batch_size = max(1, self._scenario.consumer_batch_size)

        while True:
            try:
                await asyncio.sleep(interval)
                drain_start = monotonic_now()
                drained = await buffer.drain(max_chunks=batch_size, cancellation_token=token)
                drain_latency = monotonic_now() - drain_start
                self._metrics.buffer_drain_latency_seconds += drain_latency
                self._metrics.buffer_drained_chunks += len(drained)
                self._observability.record_latency("buffer.drain", drain_latency, stage_name=self._scenario.name)

                if drained:
                    consumer_lag = max(0.0, monotonic_now() - min(chunk.start_time for chunk in drained))
                    self._metrics.consumer_lag_seconds_total += consumer_lag
                    self._metrics.consumer_lag_seconds_max = max(self._metrics.consumer_lag_seconds_max, consumer_lag)
                    self._observability.record_latency("consumer.lag", consumer_lag, stage_name=self._scenario.name)

                if processing_delay > 0:
                    await asyncio.sleep(processing_delay)
            except asyncio.CancelledError:
                break
            except PipelineCancelledError:
                break


def build_reference_scenarios() -> list[FlowScenario]:
    """Return the six requested validation scenarios."""

    return [
        FlowScenario(name="balanced_flow", run_seconds=1.0, producer_interval_seconds=0.02, consumer_interval_seconds=0.02, consumer_processing_seconds=0.0, queue_maxsize=16, buffer_max_duration_seconds=1.0, queue_overflow_strategy=QueueOverflowStrategy.BLOCK, buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST),
        FlowScenario(name="slow_consumer", run_seconds=1.0, producer_interval_seconds=0.01, consumer_interval_seconds=0.05, consumer_processing_seconds=0.02, queue_maxsize=8, buffer_max_duration_seconds=0.5, queue_overflow_strategy=QueueOverflowStrategy.DROP_OLDEST, buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST),
        FlowScenario(name="fast_consumer", run_seconds=1.0, producer_interval_seconds=0.04, consumer_interval_seconds=0.01, consumer_processing_seconds=0.0, queue_maxsize=16, buffer_max_duration_seconds=1.5, queue_overflow_strategy=QueueOverflowStrategy.BLOCK, buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST),
        FlowScenario(name="burst_production", run_seconds=1.0, producer_interval_seconds=0.03, consumer_interval_seconds=0.03, consumer_processing_seconds=0.01, burst_start_seconds=0.35, burst_duration_seconds=0.2, burst_multiplier=0.25, queue_maxsize=10, buffer_max_duration_seconds=0.75, queue_overflow_strategy=QueueOverflowStrategy.DROP_OLDEST, buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST),
        FlowScenario(name="cancellation_during_active_flow", run_seconds=1.0, producer_interval_seconds=0.02, consumer_interval_seconds=0.03, consumer_processing_seconds=0.01, cancel_after_seconds=0.35, queue_maxsize=8, buffer_max_duration_seconds=0.5, queue_overflow_strategy=QueueOverflowStrategy.BLOCK, buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST),
        FlowScenario(name="overflow_pressure", run_seconds=1.0, producer_interval_seconds=0.008, consumer_interval_seconds=0.06, consumer_processing_seconds=0.015, consumer_batch_size=1, queue_maxsize=4, buffer_max_duration_seconds=0.25, buffer_max_chunks=4, queue_overflow_strategy=QueueOverflowStrategy.DROP_OLDEST, buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST),
    ]


async def run_all_reference_scenarios(scenarios: Sequence[FlowScenario] | None = None, *, observability_sink: VoiceObservabilitySink | None = None) -> list[FlowHarnessReport]:
    """Convenience helper for tests and local development runs."""

    reports: list[FlowHarnessReport] = []
    for scenario in (scenarios or build_reference_scenarios()):
        harness = RealtimeFlowHarness(scenario, observability_sink=observability_sink)
        reports.append(await harness.run())
    return reports
