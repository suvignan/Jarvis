"""Realtime STT diagnostics runner for Phase 3B.3.

Why this file exists
- Provide a small operational playground for validating streaming STT
  orchestration before any UI, hardware microphone, or playback integration.

Orchestration responsibility
- Feed simulated audio chunks into the streaming transcriber, surface partial
  and final transcript events, and gather timing and stability metrics.

Realtime implications
- Exercises producer/consumer imbalance, rolling window trimming, decode delay,
  and cancellation mid-decode using the existing queue and transcriber stack.

Stability tradeoffs
- The runner intentionally uses a simulated provider so partial transcript
  churn and stabilization behavior can be reproduced deterministically.

Cancellation behavior
- Supports interruption testing by cancelling the shared token and closing the
  queue while a decode is in progress.

Latency implications
- Prints decode latency and cancellation timings so regressions are easy to
  spot during development.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, replace
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.logger import configure_logging, get_logger
from app.voice.buffering import BoundedAsyncQueue, QueueOverflowStrategy, RawAudioChunk
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, CancellationTokenSource, PipelineCancelledError, TaskCoordinator
from app.voice.coordination.scope import PipelineScope
from app.voice.observability.bootstrap import get_default_sink
from app.voice.observability.interfaces import VoiceObservabilitySink
from app.voice.transcription import (
    FinalTranscriptEvent,
    PartialTranscriptEvent,
    RollingTranscriptionWindow,
    StreamingTranscriber,
    StreamingTranscriberConfig,
    TranscriptConfidence,
    TranscriptHypothesis,
    TranscriptStabilizer,
    TranscriptTiming,
)
from app.voice.transcription.stt_provider import StreamingSTTProvider


@dataclass(slots=True)
class STTScenario:
    name: str
    run_seconds: float
    producer_interval_seconds: float
    decode_interval_seconds: float
    decode_delay_seconds: float
    queue_maxsize: int
    window_max_chunks: int
    window_max_duration_seconds: float
    partial_scripts: list[str]
    final_text: str
    cancel_after_seconds: float | None = None
    chunk_count: int | None = None


@dataclass(slots=True)
class STTRunnerMetrics:
    produced_chunks: int = 0
    partial_events: int = 0
    final_events: int = 0
    revision_count: int = 0
    decode_latency_total_seconds: float = 0.0
    decode_latency_count: int = 0
    peak_window_chunks: int = 0
    peak_window_duration_seconds: float = 0.0
    interruption_requested_at_seconds: float | None = None
    interruption_completed_at_seconds: float | None = None
    stabilization_started_at_seconds: float | None = None
    stabilization_completed_at_seconds: float | None = None
    cancellation_completed_at_seconds: float | None = None
    first_partial_at_seconds: float | None = None
    first_final_at_seconds: float | None = None


@dataclass(slots=True)
class STTRunnerReport:
    scenario: str
    metrics: STTRunnerMetrics
    total_duration_seconds: float


class _RunnerObservabilityProxy:
    """Pass-through sink that keeps the runner decoupled from sink internals."""

    def __init__(self, sink: VoiceObservabilitySink | None, metrics: STTRunnerMetrics) -> None:
        self._sink = sink or get_default_sink()
        self._metrics = metrics

    def record_transcription_window(self, window_name: str, size: int, buffered_duration_seconds: float, *, maxsize: int | None = None, max_duration_seconds: float | None = None, dropped_chunks: int | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        self._metrics.peak_window_chunks = max(self._metrics.peak_window_chunks, size)
        self._metrics.peak_window_duration_seconds = max(self._metrics.peak_window_duration_seconds, buffered_duration_seconds)
        if self._sink is not None:
            self._sink.record_transcription_window(window_name, size, buffered_duration_seconds, maxsize=maxsize, max_duration_seconds=max_duration_seconds, dropped_chunks=dropped_chunks, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_stt_decode_latency(self, provider_name: str, duration_seconds: float, *, is_partial: bool, transcript_length: int | None = None, trace_id: str | None = None, pipeline_id: str | None = None, stage_name: str | None = None) -> None:
        self._metrics.decode_latency_total_seconds += duration_seconds
        self._metrics.decode_latency_count += 1
        if self._sink is not None:
            self._sink.record_stt_decode_latency(provider_name, duration_seconds, is_partial=is_partial, transcript_length=transcript_length, trace_id=trace_id, pipeline_id=pipeline_id, stage_name=stage_name)

    def record_partial_transcript_frequency(self, transcriber_name: str, count: int, *, interval_seconds: float | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_partial_transcript_frequency(transcriber_name, count, interval_seconds=interval_seconds, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_transcript_revision(self, stabilizer_name: str, revision_count: int, stable_prefix_length: int, unstable_suffix_length: int, *, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        self._metrics.revision_count = max(self._metrics.revision_count, revision_count)
        if self._sink is not None:
            self._sink.record_transcript_revision(stabilizer_name, revision_count, stable_prefix_length, unstable_suffix_length, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_transcription_throughput(self, transcriber_name: str, chars_per_second: float, *, tokens_per_second: float | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_transcription_throughput(transcriber_name, chars_per_second, tokens_per_second=tokens_per_second, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_dropped_chunks(self, stage_name: str, count: int = 1, *, reason: str | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_dropped_chunks(stage_name, count, reason=reason, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_interruption_timing(self, interruption_name: str, duration_seconds: float, *, reason: str | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_interruption_timing(interruption_name, duration_seconds, reason=reason, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_queue_depth(self, queue_name: str, size: int, *, maxsize: int | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_queue_depth(queue_name, size, maxsize=maxsize, trace_id=trace_id, pipeline_id=pipeline_id)

    def record_pipeline_timing(self, pipeline_id: str, state, duration_seconds: float, *, trace_id: str | None = None, stage_name: str | None = None) -> None:
        if self._sink is not None:
            self._sink.record_pipeline_timing(pipeline_id, state, duration_seconds, trace_id=trace_id, stage_name=stage_name)


class SimulatedStreamingSTTProvider(StreamingSTTProvider):
    """Deterministic provider used by the diagnostics runner."""

    def __init__(self, scenario: STTScenario) -> None:
        self._scenario = scenario
        self.provider_name = f"simulated.{scenario.name}"
        self._decode_index = 0

    async def _sleep_with_cancellation(self, duration_seconds: float, cancellation_token: CancellationToken | None) -> None:
        deadline = monotonic_now() + max(0.0, duration_seconds)
        while True:
            remaining = deadline - monotonic_now()
            if remaining <= 0:
                return
            if cancellation_token is not None and cancellation_token.is_cancelled:
                raise PipelineCancelledError(cancellation_token.reason or "transcription cancelled")
            await asyncio.sleep(min(0.02, remaining))

    async def decode_window(
        self,
        window: RollingTranscriptionWindow,
        *,
        final: bool = False,
        cancellation_token: CancellationToken | None = None,
    ) -> TranscriptHypothesis:
        await self._sleep_with_cancellation(self._scenario.decode_delay_seconds, cancellation_token)

        if cancellation_token is not None and cancellation_token.is_cancelled:
            raise PipelineCancelledError(cancellation_token.reason or "transcription cancelled")

        if final:
            text = self._scenario.final_text
        else:
            index = min(self._decode_index, len(self._scenario.partial_scripts) - 1)
            text = self._scenario.partial_scripts[index]

        self._decode_index += 1
        now = monotonic_now()
        return TranscriptHypothesis(
            text=text,
            is_final=final,
            confidence=TranscriptConfidence(score=0.92 if text else 0.0, provider_name=self.provider_name, token_count=len(text.split()) if text else 0),
            timing=TranscriptTiming(
                window_start_seconds=window.window_start_seconds,
                window_end_seconds=window.window_end_seconds,
                decode_started_at=now - self._scenario.decode_delay_seconds,
                decode_finished_at=now,
            ),
            chunk_count=window.chunk_count,
            window_name=window.name,
            chunk_start_index=window.oldest_sequence_index,
            chunk_end_index=window.newest_sequence_index,
        )

    async def aclose(self) -> None:
        return None


def _default_scenarios() -> list[STTScenario]:
    return [
        STTScenario(
            name="steady_partial_stream",
            run_seconds=1.2,
            producer_interval_seconds=0.02,
            decode_interval_seconds=0.18,
            decode_delay_seconds=0.03,
            queue_maxsize=16,
            window_max_chunks=12,
            window_max_duration_seconds=0.8,
            partial_scripts=["hello", "hello world", "hello world from", "hello world from jarvis"],
            final_text="hello world from jarvis",
        ),
        STTScenario(
            name="rapid_partial_revisions",
            run_seconds=1.0,
            producer_interval_seconds=0.015,
            decode_interval_seconds=0.08,
            decode_delay_seconds=0.02,
            queue_maxsize=12,
            window_max_chunks=10,
            window_max_duration_seconds=0.55,
            partial_scripts=["jarvis local", "jarvis lava", "jarvis local", "jarvis layer", "jarvis local assistant"],
            final_text="jarvis local assistant",
        ),
        STTScenario(
            name="delayed_decode",
            run_seconds=1.2,
            producer_interval_seconds=0.018,
            decode_interval_seconds=0.18,
            decode_delay_seconds=0.18,
            queue_maxsize=10,
            window_max_chunks=14,
            window_max_duration_seconds=0.9,
            partial_scripts=["streaming", "streaming stt", "streaming stt runner"],
            final_text="streaming stt runner",
        ),
        STTScenario(
            name="interruption_mid_decode",
            run_seconds=1.2,
            producer_interval_seconds=0.02,
            decode_interval_seconds=0.08,
            decode_delay_seconds=0.12,
            queue_maxsize=8,
            window_max_chunks=10,
            window_max_duration_seconds=0.6,
            partial_scripts=["cancel", "cancel during", "cancel during decode"],
            final_text="cancel during decode",
            cancel_after_seconds=0.22,
        ),
        STTScenario(
            name="rolling_window_pressure",
            run_seconds=1.1,
            producer_interval_seconds=0.008,
            decode_interval_seconds=0.16,
            decode_delay_seconds=0.03,
            queue_maxsize=6,
            window_max_chunks=4,
            window_max_duration_seconds=0.18,
            partial_scripts=["window pressure", "window pressure test", "window pressure test with trims"],
            final_text="window pressure test with trims",
        ),
        STTScenario(
            name="transcript_stabilization_focus",
            run_seconds=1.2,
            producer_interval_seconds=0.02,
            decode_interval_seconds=0.1,
            decode_delay_seconds=0.025,
            queue_maxsize=12,
            window_max_chunks=12,
            window_max_duration_seconds=0.75,
            partial_scripts=["jarvis", "jarvis local", "jarvis local assistant", "jarvis local assistant ready"],
            final_text="jarvis local assistant ready",
        ),
    ]


SCENARIO_ALIASES = {
    "steady_partial_stream": "steady_partial_stream",
    "rapid_partial_revisions": "rapid_partial_revisions",
    "delayed_decode": "delayed_decode",
    "interruption_mid_decode": "interruption_mid_decode",
    "rolling_window_pressure": "rolling_window_pressure",
    "transcript_stabilization_focus": "transcript_stabilization_focus",
}


def _scenario_catalog() -> dict[str, STTScenario]:
    return {scenario.name: scenario for scenario in _default_scenarios()}


def _apply_overrides(scenario: STTScenario, args: argparse.Namespace) -> STTScenario:
    overrides: dict[str, object] = {}
    if args.duration is not None:
        overrides["run_seconds"] = args.duration
    if args.cancel_after is not None:
        overrides["cancel_after_seconds"] = args.cancel_after
    if args.producer_interval is not None:
        overrides["producer_interval_seconds"] = args.producer_interval
    if args.decode_interval is not None:
        overrides["decode_interval_seconds"] = args.decode_interval
    if args.decode_delay is not None:
        overrides["decode_delay_seconds"] = args.decode_delay
    if args.queue_maxsize is not None:
        overrides["queue_maxsize"] = args.queue_maxsize
    if args.window_max_chunks is not None:
        overrides["window_max_chunks"] = args.window_max_chunks
    if args.window_max_duration is not None:
        overrides["window_max_duration_seconds"] = args.window_max_duration
    return replace(scenario, **overrides)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Phase 3B.3 realtime STT diagnostics scenarios.")
    parser.add_argument("--scenario", choices=sorted(SCENARIO_ALIASES), help="Run a single named scenario.")
    parser.add_argument("--all", action="store_true", help="Run all predefined scenarios.")
    parser.add_argument("--duration", type=float, help="Override scenario runtime in seconds.")
    parser.add_argument("--cancel-after", type=float, dest="cancel_after", help="Cancel after this many seconds.")
    parser.add_argument("--producer-interval", type=float, help="Override simulated chunk interval in seconds.")
    parser.add_argument("--decode-interval", type=float, help="Override decode cadence in seconds.")
    parser.add_argument("--decode-delay", type=float, help="Override provider decode delay in seconds.")
    parser.add_argument("--queue-maxsize", type=int, help="Override the bounded queue size.")
    parser.add_argument("--window-max-chunks", type=int, help="Override the rolling window chunk bound.")
    parser.add_argument("--window-max-duration", type=float, help="Override the rolling window duration bound in seconds.")
    return parser


def resolve_scenarios(args: argparse.Namespace) -> list[STTScenario]:
    catalog = _scenario_catalog()
    if args.all:
        ordered = [
            "steady_partial_stream",
            "rapid_partial_revisions",
            "delayed_decode",
            "interruption_mid_decode",
            "rolling_window_pressure",
            "transcript_stabilization_focus",
        ]
        return [_apply_overrides(catalog[name], args) for name in ordered]

    chosen = args.scenario or "steady_partial_stream"
    return [_apply_overrides(catalog[SCENARIO_ALIASES[chosen]], args)]


def _build_audit_lines(report: STTRunnerReport, scenario: STTScenario) -> list[str]:
    metrics = report.metrics
    avg_decode_latency = metrics.decode_latency_total_seconds / metrics.decode_latency_count if metrics.decode_latency_count else 0.0

    stability_note = "good"
    if metrics.partial_events == 0:
        stability_note = "poor - no partial hypotheses were emitted"
    elif metrics.revision_count > max(1, metrics.partial_events) * 2:
        stability_note = "watch - revision churn is high relative to partial output"

    latency_note = "good"
    if avg_decode_latency > max(0.10, scenario.decode_delay_seconds * 1.5):
        latency_note = f"watch - average decode latency is {avg_decode_latency:.3f}s"

    interruption_note = "not exercised"
    if metrics.interruption_requested_at_seconds is not None:
        if metrics.cancellation_completed_at_seconds is None:
            interruption_note = "poor - interruption was requested but cancellation completion was not measured"
        elif metrics.cancellation_completed_at_seconds <= 0.25:
            interruption_note = f"good - cancellation completed in {metrics.cancellation_completed_at_seconds:.3f}s"
        else:
            interruption_note = f"watch - cancellation completed in {metrics.cancellation_completed_at_seconds:.3f}s"

    window_note = "good"
    if metrics.peak_window_chunks > scenario.window_max_chunks or metrics.peak_window_duration_seconds > scenario.window_max_duration_seconds + 0.01:
        window_note = "poor - rolling window exceeded its configured bounds"
    elif metrics.peak_window_chunks >= scenario.window_max_chunks or metrics.peak_window_duration_seconds >= scenario.window_max_duration_seconds * 0.9:
        window_note = "watch - rolling window operated near its bounds"

    partial_note = "good"
    if metrics.partial_events == 0:
        partial_note = "poor - no partial output to validate user-facing usefulness"
    elif metrics.first_partial_at_seconds is not None and metrics.first_partial_at_seconds > 0.5:
        partial_note = f"watch - first partial arrived at {metrics.first_partial_at_seconds:.3f}s"

    observability_note = "good - queue, window, decode, revision, and interruption metrics were captured"
    if metrics.decode_latency_count == 0 or metrics.peak_window_chunks == 0:
        observability_note = "watch - observability emitted some signals, but the run did not exercise the full telemetry surface"

    readiness_note = "watch - transcriber orchestration is reusable, but LLM token flow is not yet in this path"
    if metrics.partial_events > 0 and metrics.final_events > 0 and metrics.interruption_requested_at_seconds is None:
        readiness_note = "good - the transcript path is stable enough for a downstream LLM stage, with the caveat that cancellation paths still need real-world validation"

    return [
        f"  transcript stability quality: {stability_note}",
        f"  decode latency behavior: {latency_note}",
        f"  interruption responsiveness: {interruption_note}",
        f"  rolling window safety: {window_note}",
        f"  partial transcript usability: {partial_note}",
        f"  observability usefulness: {observability_note}",
        f"  readiness for streaming LLM integration: {readiness_note}",
    ]


def _format_summary(report: STTRunnerReport, scenario: STTScenario) -> str:
    metrics = report.metrics
    avg_decode_latency = metrics.decode_latency_total_seconds / metrics.decode_latency_count if metrics.decode_latency_count else 0.0
    lines = [
        f"Scenario: {report.scenario}",
        f"  partial transcript updates: {metrics.partial_events}",
        f"  finalized transcript segments: {metrics.final_events}",
        f"  transcript revision counts: {metrics.revision_count}",
        f"  avg decode latency: {avg_decode_latency:.6f}s",
        f"  rolling window size: {metrics.peak_window_chunks} chunks / {metrics.peak_window_duration_seconds:.4f}s",
        f"  interruption timing: {metrics.interruption_requested_at_seconds:.6f}s" if metrics.interruption_requested_at_seconds is not None else "  interruption timing: n/a",
        f"  stabilization timing: {metrics.stabilization_started_at_seconds:.6f}s" if metrics.stabilization_started_at_seconds is not None else "  stabilization timing: n/a",
        f"  cancellation completion timing: {metrics.cancellation_completed_at_seconds:.6f}s" if metrics.cancellation_completed_at_seconds is not None else "  cancellation completion timing: n/a",
    ]
    lines.append("Audit:")
    lines.extend(_build_audit_lines(report, scenario))
    return "\n".join(lines)


def _format_event_line(elapsed_seconds: float, event: PartialTranscriptEvent | FinalTranscriptEvent) -> str:
    if isinstance(event, PartialTranscriptEvent):
        return (
            f"[{elapsed_seconds:7.3f}s] partial rev={event.revision.revision_index} decode={event.timing.decode_latency_seconds:.3f}s "
            f"stable='{event.stable_prefix}' unstable='{event.unstable_suffix}'"
        )
    return (
        f"[{elapsed_seconds:7.3f}s] final   rev={event.revision.revision_index} decode={event.timing.decode_latency_seconds:.3f}s text='{event.text}'"
    )


async def _run_scenario(scenario: STTScenario) -> STTRunnerReport:
    start = monotonic_now()
    metrics = STTRunnerMetrics()
    proxy = _RunnerObservabilityProxy(get_default_sink(), metrics)
    coordinator = TaskCoordinator()
    coordinator.set_observability(proxy)
    scope = PipelineScope(coordinator=coordinator, observability=proxy, name=scenario.name)
    queue = BoundedAsyncQueue[RawAudioChunk](maxsize=scenario.queue_maxsize, overflow_strategy=QueueOverflowStrategy.BLOCK, name=f"{scenario.name}.audio_queue", observability=proxy)
    window = RollingTranscriptionWindow(name=f"{scenario.name}.window", max_chunks=scenario.window_max_chunks, max_duration_seconds=scenario.window_max_duration_seconds, observability_sink=proxy)
    provider = SimulatedStreamingSTTProvider(scenario)
    transcriber = StreamingTranscriber(
        provider,
        window=window,
        stabilizer=TranscriptStabilizer(name=f"{scenario.name}.stabilizer"),
        config=StreamingTranscriberConfig(decode_interval_seconds=scenario.decode_interval_seconds, min_chunks_per_decode=1, min_duration_per_decode_seconds=0.0, flush_final_window=True),
        name=scenario.name,
        observability_sink=proxy,
    )

    scope.register(queue, name="audio_queue")
    scope.register(transcriber, name="streaming_transcriber")
    cts = CancellationTokenSource()

    async def produce_audio() -> None:
        chunk_count = scenario.chunk_count or int(max(1, scenario.run_seconds / max(0.001, scenario.producer_interval_seconds)))
        for index in range(chunk_count):
            if cts.token.is_cancelled:
                break
            chunk = RawAudioChunk.create(
                samples=bytes(320),
                sample_rate=16000,
                num_channels=1,
                duration=scenario.producer_interval_seconds,
                sequence_index=index,
            )
            await queue.enqueue(chunk, cancellation_token=cts.token)
            metrics.produced_chunks += 1
            await asyncio.sleep(max(0.0, scenario.producer_interval_seconds))
        await queue.close()

    async def cancel_midflow() -> None:
        if scenario.cancel_after_seconds is None:
            return
        await asyncio.sleep(max(0.0, scenario.cancel_after_seconds))
        metrics.interruption_requested_at_seconds = monotonic_now() - start
        cts.cancel("diagnostics interruption")
        await queue.close()

    async def consume_transcript() -> None:
        try:
            async for event in transcriber.transcribe_stream(queue, cancellation_token=cts.token):
                elapsed = monotonic_now() - start
                metrics.revision_count = max(metrics.revision_count, event.revision.revision_index)
                metrics.peak_window_chunks = max(metrics.peak_window_chunks, transcriber.window.chunk_count)
                metrics.peak_window_duration_seconds = max(metrics.peak_window_duration_seconds, transcriber.window.duration_seconds)
                if isinstance(event, PartialTranscriptEvent):
                    metrics.partial_events += 1
                    if metrics.first_partial_at_seconds is None:
                        metrics.first_partial_at_seconds = elapsed
                    if event.stable_prefix and metrics.stabilization_started_at_seconds is None:
                        metrics.stabilization_started_at_seconds = elapsed
                    print(_format_event_line(elapsed, event))
                else:
                    metrics.final_events += 1
                    if metrics.first_final_at_seconds is None:
                        metrics.first_final_at_seconds = elapsed
                        metrics.stabilization_completed_at_seconds = elapsed
                    print(_format_event_line(elapsed, event))
        except PipelineCancelledError as exc:
            metrics.interruption_completed_at_seconds = monotonic_now() - start
            if metrics.interruption_requested_at_seconds is not None:
                metrics.cancellation_completed_at_seconds = metrics.interruption_completed_at_seconds - metrics.interruption_requested_at_seconds
            try:
                proxy.record_interruption_timing(scenario.name, metrics.cancellation_completed_at_seconds or 0.0, reason=str(exc))
            except Exception:
                pass

    producer_task = scope.create_task(produce_audio(), name=f"{scenario.name}.producer")
    consumer_task = scope.create_task(consume_transcript(), name=f"{scenario.name}.consumer")
    cancel_task = scope.create_task(cancel_midflow(), name=f"{scenario.name}.cancel_timer") if scenario.cancel_after_seconds is not None else None

    try:
        timeout_seconds = scenario.run_seconds + scenario.decode_delay_seconds + 1.0
        await asyncio.wait_for(asyncio.gather(producer_task, consumer_task, *( [cancel_task] if cancel_task is not None else [] ), return_exceptions=True), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        metrics.interruption_requested_at_seconds = metrics.interruption_requested_at_seconds or (monotonic_now() - start)
        cts.cancel("diagnostics timeout")
        await queue.close()
        await asyncio.gather(producer_task, consumer_task, *( [cancel_task] if cancel_task is not None else [] ), return_exceptions=True)
    finally:
        await scope.shutdown(reason=scenario.name, timeout_seconds=2.5)
        if metrics.interruption_requested_at_seconds is not None and metrics.interruption_completed_at_seconds is None:
            metrics.interruption_completed_at_seconds = monotonic_now() - start
            metrics.cancellation_completed_at_seconds = metrics.interruption_completed_at_seconds - metrics.interruption_requested_at_seconds

    total_duration = monotonic_now() - start
    return STTRunnerReport(scenario=scenario.name, metrics=metrics, total_duration_seconds=total_duration)


def main() -> int:
    configure_logging()
    parser = build_parser()
    args = parser.parse_args()
    scenarios = resolve_scenarios(args)
    logger = get_logger(__name__)
    logger.info("Starting realtime STT runner", extra={"scenario_count": len(scenarios), "scenarios": [scenario.name for scenario in scenarios]})

    async def _run() -> int:
        for scenario in scenarios:
            print(f"=== Scenario: {scenario.name} ===")
            report = await _run_scenario(scenario)
            print(_format_summary(report, scenario))
            print()
        return 0

    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
