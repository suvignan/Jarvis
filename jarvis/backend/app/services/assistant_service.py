"""The orchestration layer for one local voice turn.

This is the only layer that should know the full pipeline order:
microphone -> STT -> LLM -> TTS -> playback. The individual services stay
small and replaceable, while this class coordinates the user-facing workflow.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from pathlib import Path

import anyio

from app.ai.orchestration.ai_orchestrator import AIOrchestrationService
from app.core.config import AppSettings
from app.core.exceptions import VoicePipelineError
from app.core.logger import get_logger
from app.utils.latency_tracker import track_latency_async
from app.voice.audio_manager import AudioManager
from app.voice.live_conversation_runtime import LiveConversationRuntime
from app.voice.stt_service import WhisperCppSTTService
from app.voice.tts_service import PiperTTSService


@dataclass(slots=True)
class VoiceTurnResult:
	transcript: str
	response_text: str
	speech_path: Path | None
	playback_completed: bool
	microphone_path: Path


class AssistantService:
	"""Coordinates the complete voice pipeline without owning low-level I/O."""

	def __init__(
		self,
		settings: AppSettings,
		audio_manager: AudioManager,
		stt_service: WhisperCppSTTService,
		ai_orchestration_service: AIOrchestrationService,
		tts_service: PiperTTSService,
		live_runtime: LiveConversationRuntime | None = None,
		logger=None,
	) -> None:
		self._settings = settings
		self._audio_manager = audio_manager
		self._stt_service = stt_service
		self._ai_orchestration_service = ai_orchestration_service
		self._tts_service = tts_service
		self._live_runtime = live_runtime
		self._logger = logger or get_logger(self.__class__.__name__)

	async def process_voice_turn(
		self,
		*,
		capture_seconds: float | None = None,
		playback: bool = True,
		language: str | None = None,
	) -> VoiceTurnResult:
		"""Run the full voice pipeline.

		Async is useful here because the method spends most of its time waiting
		on blocking work: microphone capture, subprocesses, and local network
		calls. Moving those operations to worker threads keeps FastAPI's event
		loop responsive without pretending the underlying work is truly async.
		"""

		if self._live_runtime is not None:
			transcript, response_text, speech_path, playback_completed, microphone_path = await self._live_runtime.process_turn(
				capture_seconds=capture_seconds or self._settings.default_capture_seconds,
				language=language,
				playback=playback,
			)
			return VoiceTurnResult(
				transcript=transcript,
				response_text=response_text,
				speech_path=speech_path,
				playback_completed=playback_completed,
				microphone_path=microphone_path,
			)

		try:
			# Each blocking step is pushed into a worker thread. That keeps FastAPI's
			# event loop free while still letting us reuse simple synchronous code.
			async with track_latency_async("audio_capture", self._logger):
				microphone_path = await anyio.to_thread.run_sync(
					partial(self._audio_manager.record_microphone, capture_seconds)
				)
			# STT happens before the LLM so the model receives text, not audio.
			async with track_latency_async("stt", self._logger):
				transcript = await anyio.to_thread.run_sync(
					partial(self._stt_service.transcribe, microphone_path, language=language)
				)
			# The orchestration layer returns a structured response, but the voice
			# pipeline only needs the assistant text for TTS.
			async with track_latency_async("ai_orchestration", self._logger):
				response = await self._ai_orchestration_service.generate_response(
					transcript,
					system_prompt=self._settings.ollama_system_prompt,
				)
				response_text = response.content
			# TTS is the last generation step before optional playback.
			async with track_latency_async("tts", self._logger):
				speech_path = await anyio.to_thread.run_sync(
					partial(self._tts_service.synthesize, response_text)
				)

			playback_completed = False
			if playback:
				async with track_latency_async("audio_playback", self._logger):
					await anyio.to_thread.run_sync(partial(self._audio_manager.play_audio_file, speech_path))
				playback_completed = True

			return VoiceTurnResult(
				transcript=transcript,
				response_text=response_text,
				speech_path=speech_path,
				playback_completed=playback_completed,
				microphone_path=microphone_path,
			)
		except VoicePipelineError:
			raise
		except Exception as exc:  # noqa: BLE001 - normalize every pipeline failure
			raise VoicePipelineError(f"Voice pipeline failed: {exc}") from exc

	def close(self) -> None:
		# The close hook keeps shutdown logic explicit even though the current
		# implementation does not hold long-lived device handles yet.
		if self._live_runtime is not None:
			return
		self._audio_manager.close()
