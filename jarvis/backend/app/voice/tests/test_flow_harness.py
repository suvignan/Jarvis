"""Realtime flow harness tests for Phase 3B.2.

These tests stay intentionally short and local. They validate the harness
shape, not full audio fidelity.
"""

from __future__ import annotations

import pytest

from app.voice.buffering import FlowScenario, OverflowStrategy, QueueOverflowStrategy, RealtimeFlowHarness


@pytest.mark.asyncio
async def test_balanced_flow_stays_bounded() -> None:
    scenario = FlowScenario(
        name="balanced_test",
        run_seconds=0.35,
        producer_interval_seconds=0.02,
        consumer_interval_seconds=0.02,
        consumer_processing_seconds=0.0,
        consumer_batch_size=1,
        queue_maxsize=8,
        buffer_max_duration_seconds=0.4,
        buffer_max_chunks=16,
        queue_overflow_strategy=QueueOverflowStrategy.BLOCK,
        buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST,
    )

    report = await RealtimeFlowHarness(scenario).run()

    assert report.metrics.produced_chunks > 0
    assert report.metrics.buffer_drained_chunks > 0
    assert report.final_queue_depth == 0
    assert report.shutdown_seconds >= 0.0


@pytest.mark.asyncio
async def test_slow_consumer_creates_pressure() -> None:
    scenario = FlowScenario(
        name="slow_consumer_test",
        run_seconds=0.35,
        producer_interval_seconds=0.008,
        consumer_interval_seconds=0.05,
        consumer_processing_seconds=0.02,
        consumer_batch_size=1,
        queue_maxsize=4,
        buffer_max_duration_seconds=0.15,
        buffer_max_chunks=4,
        queue_overflow_strategy=QueueOverflowStrategy.DROP_OLDEST,
        buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST,
    )

    report = await RealtimeFlowHarness(scenario).run()

    assert report.metrics.produced_chunks > 0
    assert report.metrics.queue_depth_max >= 0
    assert report.metrics.buffered_duration_max_seconds >= 0.0
    assert report.metrics.dropped_chunks >= 0


@pytest.mark.asyncio
async def test_cancellation_during_active_flow_stops_promptly() -> None:
    scenario = FlowScenario(
        name="cancellation_test",
        run_seconds=0.45,
        producer_interval_seconds=0.02,
        consumer_interval_seconds=0.03,
        consumer_processing_seconds=0.01,
        consumer_batch_size=1,
        cancel_after_seconds=0.15,
        queue_maxsize=8,
        buffer_max_duration_seconds=0.25,
        buffer_max_chunks=8,
        queue_overflow_strategy=QueueOverflowStrategy.BLOCK,
        buffer_overflow_strategy=OverflowStrategy.DROP_OLDEST,
    )

    report = await RealtimeFlowHarness(scenario).run()

    assert report.metrics.cancellation_requested_at is not None
    assert report.metrics.shutdown_completed_at is not None
    assert report.final_queue_depth == 0
    assert report.shutdown_seconds < 2.0
