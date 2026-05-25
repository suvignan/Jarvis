"""Coordinate live microphone chunks, silence detection, and turn readiness."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import AsyncIterator

from app.voice.buffering.audio_buffer import RollingAudioBuffer
from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.buffering.queue import BoundedAsyncQueue
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink
from app.voice.synthesis.interruption_controller import InterruptionController

from .input_metrics import InputMetrics
from .input_provider import AudioInputProvider
from .silence_detector import AudioSilenceObservation, SilenceDetector
from .turn_detector import TurnDecision, TurnDecisionKind, TurnDetector


class LiveInputEventKind(str, Enum):
	CHUNK_CAPTURED = "chunk_captured"
	VOICE_ACTIVITY = "voice_activity"
	SILENCE = "silence"
	TURN_READY = "turn_ready"
	INTERRUPTION = "interruption"


@dataclass(slots=True)
class LiveInputEvent:
	kind: LiveInputEventKind
	chunk: RawAudioChunk
	observation: AudioSilenceObservation
	decision: TurnDecision | None = None
	buffered_duration_seconds: float = 0.0
	queue_depth: int = 0
	interrupted: bool = False
	reason: str | None = None


class LiveAudioInputCoordinator:
	"""Convert microphone chunks into bounded, interruption-aware input events."""

	def __init__(
		self,
		provider: AudioInputProvider,
		queue: BoundedAsyncQueue[RawAudioChunk],
		rolling_buffer: RollingAudioBuffer,
		silence_detector: SilenceDetector | None = None,
		turn_detector: TurnDetector | None = None,
		*,
		interruption_controller: InterruptionController | None = None,
		metrics: InputMetrics | None = None,
		observability_sink: VoiceObservabilitySink | None = None,
		name: str = "live_audio_input",
	) -> None:
		self._provider = provider
		self._queue = queue
		self._buffer = rolling_buffer
		self._silence_detector = silence_detector or SilenceDetector()
		self._turn_detector = turn_detector or TurnDetector()
		self._interruption_controller = interruption_controller
		self._metrics = metrics or InputMetrics()
		self._sink = observability_sink or NoopVoiceObservability()
		self._name = name
		self._started_at = monotonic_now()

	@property
	def metrics(self) -> InputMetrics:
		return self._metrics

	async def run(self, *, cancellation_token: CancellationToken | None = None, interrupt_active: bool = False) -> AsyncIterator[LiveInputEvent]:
		try:
			async for chunk in self._provider.stream(cancellation_token=cancellation_token):
				if cancellation_token is not None and cancellation_token.is_cancelled:
					raise PipelineCancelledError(cancellation_token.reason or "live input cancelled")

				self._metrics.captured_chunks += 1
				observation = self._silence_detector.measure(chunk)
				self._metrics.last_amplitude = observation.amplitude
				if observation.is_silent:
					self._metrics.silence_chunks += 1
				else:
					self._metrics.speech_chunks += 1

				buffer_start = monotonic_now()
				await self._buffer.append_async(chunk, cancellation_token=cancellation_token)
				buffered_duration = self._buffer.buffered_duration
				self._metrics.observe_buffer_duration(buffered_duration)

				queued = await self._queue.enqueue(chunk, cancellation_token=cancellation_token)
				if not queued:
					self._metrics.dropped_chunks += 1
				self._metrics.observe_queue_depth(self._queue.current_size)

				try:
					self._sink.record_latency(
						"audio_input.ingest",
						monotonic_now() - buffer_start,
						stage_name=self._name,
					)
				except Exception:
					pass

				for decision in self._turn_detector.update(
					is_voice_activity=not observation.is_silent,
					chunk_duration_seconds=chunk.duration,
					interrupt_active=interrupt_active,
				):
					if decision.kind == TurnDecisionKind.TURN_STARTED:
						self._metrics.turns_started += 1
					elif decision.kind == TurnDecisionKind.TURN_READY:
						self._metrics.turns_ready += 1
						try:
							self._sink.record_interruption_timing(
								self._name,
								monotonic_now() - self._started_at,
								reason=decision.reason,
							)
						except Exception:
							pass
					elif decision.kind == TurnDecisionKind.INTERRUPTION_REQUESTED:
						self._metrics.interruption_requests += 1
						if self._interruption_controller is not None:
							self._interruption_controller.signal_interruption(decision.reason, source=self._name)

					event_kind = LiveInputEventKind.SILENCE if observation.is_silent else LiveInputEventKind.VOICE_ACTIVITY
					if decision.kind == TurnDecisionKind.TURN_READY:
						event_kind = LiveInputEventKind.TURN_READY
					elif decision.kind == TurnDecisionKind.INTERRUPTION_REQUESTED:
						event_kind = LiveInputEventKind.INTERRUPTION

					yield LiveInputEvent(
						kind=event_kind,
						chunk=chunk,
						observation=observation,
						decision=decision,
						buffered_duration_seconds=buffered_duration,
						queue_depth=self._queue.current_size,
						interrupted=decision.kind == TurnDecisionKind.INTERRUPTION_REQUESTED,
						reason=decision.reason,
					)
		except PipelineCancelledError:
			raise
		finally:
			await self.aclose()

	async def aclose(self) -> None:
		try:
			await self._provider.aclose()
		finally:
			await self._buffer.aclose()
			await self._queue.close()
