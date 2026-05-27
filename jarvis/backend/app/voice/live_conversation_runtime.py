"""Lifecycle-owned live conversational runtime.

This module wires live microphone capture, turn readiness detection, STT, LLM,
and bounded synthesis playback into one deterministic runtime owner.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path

import anyio

from app.ai.orchestration.ai_orchestrator import AIOrchestrationService
from app.core.config import AppSettings
from app.core.exceptions import ExternalServiceError, VoicePipelineError
from app.core.logger import get_logger
from app.api.middleware import get_request_id
from app.core.runtime_event_hub import get_runtime_event_hub
from app.voice.audio_input import (
	InputMetrics,
	LiveAudioInputCoordinator,
	LiveInputEventKind,
	SilenceDetector,
	SoundDeviceMicrophoneProvider,
	TurnDetector,
	TurnDetectorConfig,
)
from app.voice.audio_output import DeviceManager, InterruptionBridge, OutputCoordinator
from app.voice.buffering import BoundedAsyncQueue, RawAudioChunk, RollingAudioBuffer
from app.voice.coordination.primitives import TaskCoordinator
from app.voice.coordination.scope import PipelineScope
from app.voice.generation.token_models import FinalizedResponseChunk, SentenceBoundaryReason
from app.voice.observability.bootstrap import get_default_sink
from app.voice.observability.interfaces import VoiceObservabilitySink
from app.voice.stt_service import WhisperCppSTTService
from app.voice.transcription.streaming_transcriber import StreamingTranscriber
from app.voice.transcription.transcript_models import FinalTranscriptEvent, PartialTranscriptEvent
from app.voice.transcription.whisper_streaming_provider import WhisperStreamingProvider
from app.voice.synthesis import PiperStreamingProvider, SpeechSynthesizer


@dataclass(slots=True)
class TurnTranscriptResult:
	text: str
	confidence_score: float | None


class LiveConversationRuntime:
	"""Own realtime conversation resources and run one live conversational turn."""

	def __init__(
		self,
		settings: AppSettings,
		stt_service: WhisperCppSTTService,
		ai_orchestration_service: AIOrchestrationService,
		*,
		observability_sink: VoiceObservabilitySink | None = None,
		logger=None,
	) -> None:
		self._settings = settings
		self._stt_service = stt_service
		self._ai_service = ai_orchestration_service
		self._sink = observability_sink or get_default_sink()
		self._logger = logger or get_logger(self.__class__.__name__)

		self._task_coordinator = TaskCoordinator()
		self._task_coordinator.set_observability(self._sink)
		self._scope = PipelineScope(
			coordinator=self._task_coordinator,
			observability=self._sink,
			name="live_conversation_runtime",
		)

		self._interruption_controller = None
		self._speech_synthesizer = None
		self._output_coordinator = None
		self._interruption_bridge = None
		self._device_manager = None

		self._started = False
		self._playback_available = False
		self._turn_lock = asyncio.Lock()
		self._event_hub = get_runtime_event_hub()

	def _publish_event(self, event_type: str, payload: dict[str, object] | None = None) -> None:
		self._event_hub.publish(event_type, payload=payload)

	def _publish_state(self, state: str, *, source: str, reason: str | None = None) -> None:
		self._publish_event(
			"runtime_state_changed",
			{"state": state, "source": source, "reason": reason},
		)

	def _log_turn_stage(self, stage: str, **extra: object) -> None:
		self._logger.info(f"[TURN] {stage}", extra={"request_id": get_request_id() or "unknown", **extra})

	async def start(self) -> None:
		if self._started:
			return

		from app.voice.synthesis.interruption_controller import InterruptionController

		self._interruption_controller = InterruptionController()

		if self._settings.piper_binary_path.exists() and self._settings.piper_model_path.exists():
			provider = PiperStreamingProvider(
				self._settings.piper_binary_path,
				self._settings.piper_model_path,
				sample_rate_hz=self._settings.audio_sample_rate,
			)
			self._speech_synthesizer = SpeechSynthesizer(provider=provider, observability_sink=self._sink)
			self._device_manager = DeviceManager()
			self._output_coordinator = OutputCoordinator(
				self._device_manager,
				self._speech_synthesizer.playback_queue,
				self._interruption_controller,
				task_coordinator=self._task_coordinator,
			)
			self._interruption_bridge = InterruptionBridge(self._interruption_controller, self._output_coordinator)

			self._scope.register(self._speech_synthesizer, name="speech_synthesizer")
			self._scope.register(self._device_manager, name="device_manager")
			self._scope.register(self._output_coordinator, name="output_coordinator")
			self._scope.register(self._interruption_bridge, name="interruption_bridge")

			await self._output_coordinator.start()
			await self._interruption_bridge.start(task_coordinator=self._task_coordinator)
			self._playback_available = True
		else:
			self._logger.warning("Live runtime started without playback path; Piper assets unavailable")
			self._playback_available = False

		self._started = True

	async def aclose(self) -> None:
		if not self._started:
			return
		await self._scope.shutdown(reason="live_runtime_shutdown", timeout_seconds=5.0)
		self._started = False

	async def process_turn(
		self,
		*,
		capture_seconds: float,
		language: str | None = None,
		playback: bool = True,
	) -> tuple[str, str, Path | None, bool, Path]:
		if not self._started:
			raise VoicePipelineError("Live runtime is not started")

		async with self._turn_lock:
			return await self._process_turn_locked(
				capture_seconds=capture_seconds,
				language=language,
				playback=playback,
			)

	async def _process_turn_locked(
		self,
		*,
		capture_seconds: float,
		language: str | None,
		playback: bool,
	) -> tuple[str, str, Path | None, bool, Path]:
		assert self._interruption_controller is not None
		if playback and (not self._playback_available or self._speech_synthesizer is None):
			raise ExternalServiceError("Playback requested but Piper synthesis/runtime output path is unavailable")

		self._interruption_controller.reset()
		self._log_turn_stage("capture", mode="live_runtime")
		self._publish_state("listening", source="live_runtime", reason="capture_started")
		self._publish_event("listening_started", {"capture_seconds": capture_seconds})

		try:
			turn_chunks = await self._capture_turn_chunks(capture_seconds=capture_seconds)
			if not turn_chunks:
				raise VoicePipelineError("No live speech turn was detected")

			self._publish_event("listening_finished", {"chunk_count": len(turn_chunks)})
			self._publish_state("transcribing", source="live_runtime", reason="speech_capture_complete")
			self._log_turn_stage("stt", mode="live_runtime")

			microphone_path = self._write_turn_wav(turn_chunks)
			transcript_result = await self._transcribe_turn_chunks(turn_chunks, language=language)
			transcript = transcript_result.text.strip()
			if transcript_result.confidence_score is not None and transcript_result.confidence_score < 0.35:
				self._logger.warning(
					"[STT] low confidence",
					extra={
						"confidence": round(transcript_result.confidence_score, 3),
						"chunk_count": len(turn_chunks),
					},
				)
			if not transcript:
				return self._graceful_empty_turn_response(microphone_path)
			self._publish_state("thinking", source="live_runtime", reason="transcript_finalized")
			self._log_turn_stage("llm", mode="live_runtime")

			response_text = await self._stream_assistant_response(transcript)

			speech_path: Path | None = None
			playback_completed = False
			if playback:
				assert self._speech_synthesizer is not None
				self._log_turn_stage("tts", mode="live_runtime")
				self._publish_state("speaking", source="live_runtime", reason="playback_started")
				self._publish_event("speaking_started", {"text_length": len(response_text)})
				chunk = FinalizedResponseChunk(
					text=response_text,
					chunk_index=0,
					token_count=len(response_text.split()),
					boundary_reason=SentenceBoundaryReason.FINAL,
					provider_name="live_runtime",
					model_name=None,
					is_final=True,
				)
				async for _audio_chunk in self._speech_synthesizer.synthesize_from_chunk(
					chunk,
					conversation_id=None,
					turn_id=None,
					cancellation_token=self._interruption_controller.cancellation_token,
				):
					await asyncio.sleep(0)
				self._log_turn_stage("playback", mode="live_runtime")

				await self._wait_for_queue_drain(timeout_seconds=4.0)
				playback_completed = not self._interruption_controller.is_interrupted
				self._publish_event("speaking_finished", {"completed": playback_completed})
				self._publish_state("idle", source="live_runtime", reason="playback_complete")
			else:
				self._publish_state("idle", source="live_runtime", reason="response_complete")

			self._publish_event(
				"assistant_response_completed",
				{"text": response_text, "playback_completed": playback_completed},
			)
			return transcript, response_text, speech_path, playback_completed, microphone_path
		except Exception as exc:
			self._publish_event("runtime_error", {"message": str(exc), "stage": "live_runtime"})
			self._publish_state("disconnected", source="live_runtime", reason="turn_failed")
			raise
		finally:
			if self._interruption_controller.is_interrupted:
				self._publish_event("interruption_triggered", {"reason": self._interruption_controller.state.reason or "interrupted"})
				self._publish_state("interrupted", source="live_runtime", reason=self._interruption_controller.state.reason)

	def _graceful_empty_turn_response(self, microphone_path: Path) -> tuple[str, str, Path | None, bool, Path]:
		self._logger.info("[STT] empty hypothesis", extra={"chunk_count": 0})
		self._logger.info("[STT] recovered gracefully", extra={"response": "I didn't catch that."})
		self._publish_event("assistant_response_completed", {"text": "I didn't catch that.", "playback_completed": False, "reason": "empty_transcript"})
		self._publish_state("idle", source="live_runtime", reason="empty_transcript")
		return "", "I didn't catch that.", None, False, microphone_path

	async def _transcribe_turn_chunks(self, turn_chunks: list[RawAudioChunk], *, language: str | None) -> TurnTranscriptResult:
		assert self._interruption_controller is not None

		provider = WhisperStreamingProvider(service=self._stt_service, settings=self._settings, logger=self._logger, language=language)
		transcriber = StreamingTranscriber(provider=provider, observability_sink=self._sink)
		queue = BoundedAsyncQueue[RawAudioChunk](
			maxsize=max(8, len(turn_chunks) + 2),
			name="live_turn_transcribe_queue",
			observability=self._sink,
		)

		async def _feed_queue() -> None:
			for chunk in turn_chunks:
				await queue.enqueue(chunk, cancellation_token=self._interruption_controller.cancellation_token)
			await queue.close()

		feed_task = asyncio.create_task(_feed_queue())
		transcript_text = ""
		confidence_score: float | None = None
		try:
			async for event in transcriber.transcribe_stream(queue, cancellation_token=self._interruption_controller.cancellation_token):
				if isinstance(event, PartialTranscriptEvent):
					transcript_text = event.text
					confidence_score = event.confidence.score
					self._publish_event(
						"transcript_partial",
						{
							"text": event.text,
							"stable_prefix": event.stable_prefix,
							"unstable_suffix": event.unstable_suffix,
							"confidence": event.confidence.score,
							"revision_index": event.revision.revision_index,
							"window_name": event.window_name,
						},
					)
					self._publish_state("transcribing", source="live_runtime", reason="partial_transcript")
				elif isinstance(event, FinalTranscriptEvent):
					transcript_text = event.text
					self._publish_event(
						"transcript_final",
						{
							"text": event.text,
							"confidence": event.confidence.score,
							"revision_index": event.revision.revision_index,
							"window_name": event.window_name,
						},
					)
					break
			return TurnTranscriptResult(text=transcript_text, confidence_score=confidence_score)
		finally:
			feed_task.cancel()
			with contextlib.suppress(Exception):
				await feed_task
			with contextlib.suppress(Exception):
				await transcriber.aclose()

	async def _stream_assistant_response(self, transcript: str) -> str:
		response_text = ""
		async for chunk in self._ai_service.stream_response(
			transcript,
			system_prompt=self._settings.ollama_system_prompt,
		):
			if chunk.delta:
				response_text = chunk.accumulated_text or f"{response_text}{chunk.delta}"
				self._publish_event(
					"assistant_token",
					{"text": chunk.delta, "accumulated_text": response_text, "chunk_index": chunk.chunk_index},
				)
				self._publish_state("responding", source="live_runtime", reason="token_streaming")

		self._publish_event(
			"assistant_response_completed",
			{"text": response_text, "chunk_count": len(response_text.split())},
		)
		return response_text

	async def _capture_turn_chunks(self, *, capture_seconds: float) -> list[RawAudioChunk]:
		assert self._interruption_controller is not None

		queue = BoundedAsyncQueue[RawAudioChunk](
			maxsize=32,
			name="live_input_queue",
			observability=self._sink,
		)
		buffer = RollingAudioBuffer(
			max_duration_seconds=max(0.8, min(8.0, capture_seconds + 0.75)),
			max_chunks=128,
			name="live_input_buffer",
			observability_sink=self._sink,
		)
		provider = SoundDeviceMicrophoneProvider(self._settings, max_buffer_chunks=64)
		turn_detector = TurnDetector(
			TurnDetectorConfig(
				minimum_speech_chunks=2,
				trailing_silence_seconds=0.45,
				interrupt_on_voice_activity=True,
			)
		)
		coordinator = LiveAudioInputCoordinator(
			provider,
			queue,
			buffer,
			SilenceDetector(threshold=0.02),
			turn_detector,
			interruption_controller=self._interruption_controller,
			metrics=InputMetrics(),
			observability_sink=self._sink,
		)

		captured: list[RawAudioChunk] = []
		collecting = False
		start = asyncio.get_running_loop().time()

		async def _consume_events() -> None:
			nonlocal collecting
			async for event in coordinator.run(interrupt_active=False):
				elapsed = asyncio.get_running_loop().time() - start
				if elapsed >= max(1.0, capture_seconds):
					break

				if event.decision is not None and event.decision.kind.value == "turn_started":
					collecting = True
				if collecting:
					captured.append(event.chunk)

				if event.kind == LiveInputEventKind.TURN_READY:
					break
				if event.kind == LiveInputEventKind.INTERRUPTION:
					self._logger.info("Live input interruption requested")

		try:
			await asyncio.wait_for(_consume_events(), timeout=max(1.5, capture_seconds + 0.75))
		except asyncio.TimeoutError:
			self._logger.warning("Live microphone capture timed out before turn readiness")
		finally:
			await coordinator.aclose()

		return captured

	def _write_turn_wav(self, chunks: list[RawAudioChunk]) -> Path:
		output = self._settings.audio_input_dir / f"live_turn_{uuid.uuid4().hex}.wav"
		output.parent.mkdir(parents=True, exist_ok=True)
		with wave.open(str(output), "wb") as wav_file:
			wav_file.setnchannels(self._settings.audio_channels)
			wav_file.setsampwidth(2)
			wav_file.setframerate(self._settings.audio_sample_rate)
			for chunk in chunks:
				wav_file.writeframes(chunk.samples)
		return output

	async def _wait_for_queue_drain(self, *, timeout_seconds: float) -> None:
		if self._speech_synthesizer is None:
			return
		loop = asyncio.get_running_loop()
		deadline = loop.time() + max(0.0, timeout_seconds)
		while loop.time() < deadline:
			queue_depth = self._speech_synthesizer.playback_queue.current_size
			if queue_depth == 0:
				return
			await asyncio.sleep(0.02)