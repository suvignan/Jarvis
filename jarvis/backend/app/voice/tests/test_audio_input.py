"""Tests for the live microphone input layer."""

from __future__ import annotations

import asyncio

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
from app.voice.synthesis.interruption_controller import InterruptionController


def _silent_chunk(sequence_index: int, duration: float = 0.02) -> RawAudioChunk:
	return RawAudioChunk.create(samples=b"\x00\x00" * 320, sample_rate=16000, num_channels=1, duration=duration, sequence_index=sequence_index)


def _voice_chunk(sequence_index: int, duration: float = 0.02) -> RawAudioChunk:
	return RawAudioChunk.create(samples=(b"\x20\x10" * 320), sample_rate=16000, num_channels=1, duration=duration, sequence_index=sequence_index)


def test_silence_detector_distinguishes_voice_from_silence() -> None:
	detector = SilenceDetector(threshold=0.01)
	assert detector.is_silent(_silent_chunk(0)) is True
	assert detector.is_silent(_voice_chunk(1)) is False


def test_turn_detector_marks_ready_after_trailing_silence() -> None:
	detector = TurnDetector(TurnDetectorConfig(minimum_speech_chunks=2, trailing_silence_seconds=0.04, interrupt_on_voice_activity=True))
	decisions = []
	decisions.extend(detector.update(is_voice_activity=True, chunk_duration_seconds=0.02, interrupt_active=False))
	decisions.extend(detector.update(is_voice_activity=True, chunk_duration_seconds=0.02, interrupt_active=False))
	decisions.extend(detector.update(is_voice_activity=False, chunk_duration_seconds=0.02, interrupt_active=False))
	decisions.extend(detector.update(is_voice_activity=False, chunk_duration_seconds=0.02, interrupt_active=False))
	assert any(decision.kind.value == "turn_started" for decision in decisions)
	assert any(decision.kind.value == "turn_ready" for decision in decisions)


def test_live_input_coordinator_emits_turn_and_interrupt_events() -> None:
	async def _run() -> None:
		chunks = [
			_silent_chunk(0),
			_silent_chunk(1),
			_voice_chunk(2),
			_voice_chunk(3),
			_silent_chunk(4),
			_silent_chunk(5),
		]
		provider = SimulatedAudioInputProvider(chunks)
		queue = BoundedAsyncQueue[RawAudioChunk](maxsize=8)
		buffer = RollingAudioBuffer(max_duration_seconds=1.0, max_chunks=8)
		interruption_controller = InterruptionController()
		metrics = InputMetrics()
		coordinator = LiveAudioInputCoordinator(
			provider,
			queue,
			buffer,
			SilenceDetector(threshold=0.01),
			TurnDetector(TurnDetectorConfig(minimum_speech_chunks=2, trailing_silence_seconds=0.02, interrupt_on_voice_activity=True)),
			interruption_controller=interruption_controller,
			metrics=metrics,
		)

		events = [event async for event in coordinator.run(interrupt_active=True)]

		assert any(event.kind == LiveInputEventKind.TURN_READY for event in events)
		assert any(event.kind == LiveInputEventKind.INTERRUPTION for event in events)
		assert metrics.captured_chunks == len(chunks)
		assert interruption_controller.is_interrupted is True

	asyncio.run(_run())