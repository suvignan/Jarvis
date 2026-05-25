"""Realtime live-input diagnostics runner for Phase 3B.7."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
	sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings
from app.core.logger import configure_logging, get_logger
from app.voice.audio_input import (
	InputMetrics,
	LiveAudioInputCoordinator,
	LiveInputEventKind,
	SilenceDetector,
	SimulatedAudioInputProvider,
	TurnDetector,
	TurnDetectorConfig,
)
from app.voice.buffering import BoundedAsyncQueue, RawAudioChunk, RollingAudioBuffer
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.scope import PipelineScope
from app.voice.observability.bootstrap import get_default_sink
from app.voice.synthesis.interruption_controller import InterruptionController


@dataclass(slots=True)
class InputRunnerMetrics:
	chunk_count: int = 0
	voice_events: int = 0
	silence_events: int = 0
	turn_ready_events: int = 0
	interruption_events: int = 0
	peak_buffer_duration_seconds: float = 0.0
	peak_queue_depth: int = 0
	started_at_seconds: float = 0.0
	completed_at_seconds: float = 0.0


def _silence_chunk(sequence_index: int, duration: float = 0.02) -> RawAudioChunk:
	return RawAudioChunk.create(
		samples=b"\x00\x00" * 320,
		sample_rate=16000,
		num_channels=1,
		duration=duration,
		sequence_index=sequence_index,
	)


def _voice_chunk(sequence_index: int, duration: float = 0.02) -> RawAudioChunk:
	return RawAudioChunk.create(
		samples=(b"\x10\x08" * 320),
		sample_rate=16000,
		num_channels=1,
		duration=duration,
		sequence_index=sequence_index,
	)


async def _run_simulation(args: argparse.Namespace) -> InputRunnerMetrics:
	get_settings()
	queue = BoundedAsyncQueue[RawAudioChunk](maxsize=args.queue_maxsize)
	rolling_buffer = RollingAudioBuffer(max_duration_seconds=args.buffer_max_duration_seconds, max_chunks=args.buffer_max_chunks)
	provider_chunks = []
	for index in range(args.silence_chunks):
		provider_chunks.append(_silence_chunk(index))
	for index in range(args.speech_chunks):
		provider_chunks.append(_voice_chunk(args.silence_chunks + index))
	for index in range(args.trailing_silence_chunks):
		provider_chunks.append(_silence_chunk(args.silence_chunks + args.speech_chunks + index))

	provider = SimulatedAudioInputProvider(provider_chunks, delay_seconds=args.chunk_delay_seconds)
	metrics = InputMetrics()
	runner_metrics = InputRunnerMetrics(started_at_seconds=monotonic_now())
	turn_detector = TurnDetector(
		TurnDetectorConfig(
			minimum_speech_chunks=args.minimum_speech_chunks,
			trailing_silence_seconds=args.trailing_silence_seconds,
			interrupt_on_voice_activity=True,
		)
	)
	interruption_controller = InterruptionController()
	coordinator = LiveAudioInputCoordinator(
		provider,
		queue,
		rolling_buffer,
		SilenceDetector(threshold=args.silence_threshold),
		turn_detector,
		interruption_controller=interruption_controller,
		metrics=metrics,
		observability_sink=get_default_sink(),
	)

	async with PipelineScope(name="realtime_input_runner") as scope:
		scope.register(coordinator, name="live-input-coordinator")
		async for event in coordinator.run(interrupt_active=args.interrupt_active):
			runner_metrics.chunk_count += 1
			runner_metrics.peak_buffer_duration_seconds = max(runner_metrics.peak_buffer_duration_seconds, event.buffered_duration_seconds)
			runner_metrics.peak_queue_depth = max(runner_metrics.peak_queue_depth, event.queue_depth)
			if event.kind == LiveInputEventKind.VOICE_ACTIVITY:
				runner_metrics.voice_events += 1
			elif event.kind == LiveInputEventKind.SILENCE:
				runner_metrics.silence_events += 1
			elif event.kind == LiveInputEventKind.TURN_READY:
				runner_metrics.turn_ready_events += 1
			elif event.kind == LiveInputEventKind.INTERRUPTION:
				runner_metrics.interruption_events += 1
			if args.verbose:
				print(f"{event.kind.value}: amplitude={event.observation.amplitude:.4f} turn={event.decision.turn_index if event.decision else 0}")

	runner_metrics.completed_at_seconds = monotonic_now()
	return runner_metrics


def main() -> int:
	parser = argparse.ArgumentParser(description="Validate live microphone input coordination.")
	parser.add_argument("--queue-maxsize", type=int, default=16)
	parser.add_argument("--buffer-max-chunks", type=int, default=32)
	parser.add_argument("--buffer-max-duration-seconds", type=float, default=1.0)
	parser.add_argument("--silence-chunks", type=int, default=8)
	parser.add_argument("--speech-chunks", type=int, default=12)
	parser.add_argument("--trailing-silence-chunks", type=int, default=8)
	parser.add_argument("--chunk-delay-seconds", type=float, default=0.0)
	parser.add_argument("--minimum-speech-chunks", type=int, default=2)
	parser.add_argument("--trailing-silence-seconds", type=float, default=0.12)
	parser.add_argument("--silence-threshold", type=float, default=0.02)
	parser.add_argument("--interrupt-active", action="store_true")
	parser.add_argument("--verbose", action="store_true")
	args = parser.parse_args()

	configure_logging(get_settings())
	logger = get_logger("realtime_input_runner")
	metrics = asyncio.run(_run_simulation(args))
	duration = max(0.0, metrics.completed_at_seconds - metrics.started_at_seconds)
	logger.info(
		"Realtime input runner completed",
		extra={
			"duration_seconds": duration,
			"chunks": metrics.chunk_count,
			"voice_events": metrics.voice_events,
			"silence_events": metrics.silence_events,
			"turn_ready_events": metrics.turn_ready_events,
			"interruption_events": metrics.interruption_events,
			"peak_buffer_duration_seconds": metrics.peak_buffer_duration_seconds,
			"peak_queue_depth": metrics.peak_queue_depth,
		},
	)
	print(
		f"input runner: chunks={metrics.chunk_count} voice={metrics.voice_events} silence={metrics.silence_events} "
		f"turn_ready={metrics.turn_ready_events} interruptions={metrics.interruption_events} "
		f"buffer_peak={metrics.peak_buffer_duration_seconds:.3f}s queue_peak={metrics.peak_queue_depth} duration={duration:.3f}s"
	)
	return 0


if __name__ == "__main__":
	raise SystemExit(main())