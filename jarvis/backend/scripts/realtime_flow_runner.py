"""One-command realtime flow scenario runner for Phase 3B.2.

Why this file exists
- Provide a tiny operational CLI for repeatedly validating the realtime flow
  harness without adding any frontend, microphone, Whisper, or playback code.

Architectural responsibility
- Select and run predefined scenarios from `app.voice.buffering.flow_harness`.
- Configure local logging/observability so the harness remains useful during
  development.
- Print compact, structured summaries at the end of each scenario.

Realtime considerations
- Keeps the runner asyncio-first and lightweight.
- Uses the existing observability sink, so queue depth, latency, drops, and
  interruption events are visible in the normal application logs.

Cancellation/latency
- Supports midflow cancellation testing via `--cancel-after` or preset
  cancellation scenarios.
- Shutdown is delegated to the harness so queue and buffer cleanup stays
  deterministic.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
from typing import Iterable

from app.core.logger import configure_logging, get_logger
from app.voice.buffering import (
    FlowScenario,
    OverflowStrategy,
    QueueOverflowStrategy,
    RealtimeFlowHarness,
    build_reference_scenarios,
)
from app.voice.observability.bootstrap import get_default_sink


SCENARIO_ALIASES = {
    "balanced": "balanced_flow",
    "slow_consumer": "slow_consumer",
    "fast_consumer": "fast_consumer",
    "burst_producer": "burst_production",
    "overflow_pressure": "overflow_pressure",
    "cancellation_midflow": "cancellation_during_active_flow",
}


def _scenario_catalog() -> dict[str, FlowScenario]:
    return {scenario.name: scenario for scenario in build_reference_scenarios()}


def _apply_overrides(scenario: FlowScenario, args: argparse.Namespace) -> FlowScenario:
    overrides: dict[str, object] = {}
    if args.duration is not None:
        overrides["run_seconds"] = args.duration
    if args.cancel_after is not None:
        overrides["cancel_after_seconds"] = args.cancel_after
    if args.producer_interval is not None:
        overrides["producer_interval_seconds"] = args.producer_interval
    if args.consumer_interval is not None:
        overrides["consumer_interval_seconds"] = args.consumer_interval
    if args.consumer_processing is not None:
        overrides["consumer_processing_seconds"] = args.consumer_processing
    if args.buffer_duration is not None:
        overrides["buffer_max_duration_seconds"] = args.buffer_duration
    if args.queue_maxsize is not None:
        overrides["queue_maxsize"] = args.queue_maxsize
    if args.burst_start is not None:
        overrides["burst_start_seconds"] = args.burst_start
    if args.burst_duration is not None:
        overrides["burst_duration_seconds"] = args.burst_duration
    if args.burst_multiplier is not None:
        overrides["burst_multiplier"] = args.burst_multiplier
    if args.queue_strategy is not None:
        overrides["queue_overflow_strategy"] = QueueOverflowStrategy(args.queue_strategy)
    if args.buffer_strategy is not None:
        overrides["buffer_overflow_strategy"] = OverflowStrategy(args.buffer_strategy)

    return replace(scenario, **overrides)


def _format_summary(report) -> str:
    metrics = report.metrics
    average_enqueue_latency = metrics.queue_enqueue_latency_seconds / metrics.produced_chunks if metrics.produced_chunks else 0.0
    average_dequeue_latency = metrics.queue_dequeue_latency_seconds / metrics.queue_dequeued_chunks if metrics.queue_dequeued_chunks else 0.0

    lines = [
        f"Scenario: {report.scenario}",
        f"  total produced chunks: {metrics.produced_chunks}",
        f"  total consumed chunks: {metrics.buffer_drained_chunks}",
        f"  dropped chunks: {metrics.dropped_chunks}",
        f"  peak queue depth: {metrics.queue_depth_max}",
        f"  peak buffered duration: {metrics.buffered_duration_max_seconds:.4f}s",
        f"  avg enqueue latency: {average_enqueue_latency:.6f}s",
        f"  avg dequeue latency: {average_dequeue_latency:.6f}s",
        f"  shutdown completion time: {report.shutdown_seconds:.6f}s",
        f"  final queue depth: {report.final_queue_depth}",
        f"  final buffer depth: {report.final_buffer_depth}",
    ]

    if metrics.cancellation_requested_at is not None:
        lines.append(f"  cancellation requested at: {metrics.cancellation_requested_at:.6f}s")
    if metrics.shutdown_completed_at is not None:
        lines.append(f"  shutdown completed at: {metrics.shutdown_completed_at:.6f}s")

    return "\n".join(lines)


async def _run_scenarios(scenarios: Iterable[FlowScenario]) -> int:
    sink = get_default_sink()
    exit_code = 0

    for scenario in scenarios:
        harness = RealtimeFlowHarness(scenario, observability_sink=sink)
        report = await harness.run()
        print(_format_summary(report))
        print()

    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Phase 3B.2 realtime flow validation scenarios.")
    parser.add_argument("--scenario", choices=sorted(SCENARIO_ALIASES), help="Run one named scenario.")
    parser.add_argument("--all", action="store_true", help="Run all predefined scenarios.")
    parser.add_argument("--duration", type=float, help="Override scenario runtime in seconds.")
    parser.add_argument("--cancel-after", type=float, dest="cancel_after", help="Trigger cancellation after this many seconds.")
    parser.add_argument("--producer-interval", type=float, help="Override producer chunk interval in seconds.")
    parser.add_argument("--consumer-interval", type=float, help="Override consumer drain interval in seconds.")
    parser.add_argument("--consumer-processing", type=float, help="Override consumer processing delay in seconds.")
    parser.add_argument("--buffer-duration", type=float, help="Override rolling buffer duration window in seconds.")
    parser.add_argument("--queue-maxsize", type=int, help="Override queue max size.")
    parser.add_argument("--burst-start", type=float, help="Override burst start time in seconds.")
    parser.add_argument("--burst-duration", type=float, help="Override burst duration in seconds.")
    parser.add_argument("--burst-multiplier", type=float, help="Override burst speed multiplier.")
    parser.add_argument("--queue-strategy", choices=[strategy.value for strategy in QueueOverflowStrategy], help="Override queue overflow strategy.")
    parser.add_argument("--buffer-strategy", choices=[strategy.value for strategy in OverflowStrategy], help="Override buffer overflow strategy.")
    return parser


def resolve_scenarios(args: argparse.Namespace) -> list[FlowScenario]:
    catalog = _scenario_catalog()

    if args.all:
        ordered_names = [
            "balanced_flow",
            "slow_consumer",
            "fast_consumer",
            "burst_production",
            "overflow_pressure",
            "cancellation_during_active_flow",
        ]
        return [_apply_overrides(catalog[name], args) for name in ordered_names]

    chosen = args.scenario or "balanced"
    catalog_name = SCENARIO_ALIASES[chosen]
    return [_apply_overrides(catalog[catalog_name], args)]


def main() -> int:
    configure_logging()
    logger = get_logger(__name__)

    parser = build_parser()
    args = parser.parse_args()

    if not args.all and not args.scenario:
        args.scenario = "balanced"

    scenarios = resolve_scenarios(args)
    logger.info("Starting realtime flow runner", extra={"scenario_count": len(scenarios), "scenarios": [scenario.name for scenario in scenarios]})
    return asyncio.run(_run_scenarios(scenarios))


if __name__ == "__main__":
    raise SystemExit(main())
