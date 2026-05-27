"""The orchestration layer for one local voice turn.

This is the only layer that should know the full pipeline order:
microphone -> STT -> LLM -> TTS -> playback. The individual services stay
small and replaceable, while this class coordinates the user-facing workflow.
"""

from __future__ import annotations

import asyncio
import base64
import struct
import time
import uuid
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import anyio

from app.ai.orchestration.ai_orchestrator import AIOrchestrationService
from app.core.config import AppSettings
from app.core.exceptions import ExternalServiceError, VoicePipelineError
from app.core.logger import get_logger
from app.api.middleware import get_request_id
from app.core.runtime_event_hub import get_runtime_event_hub
from app.utils.latency_tracker import track_latency_async
from app.voice.audio_manager import AudioManager
from app.voice.live_conversation_runtime import LiveConversationRuntime
from app.voice.stt_service import WhisperCppSTTService
from app.voice.tts_service import PiperTTSService
import numpy as np
import soundfile as sf
import librosa


@dataclass(slots=True)
class VoiceTurnResult:
	transcript: str
	response_text: str
	speech_path: Path | None
	playback_completed: bool
	microphone_path: Path
	timings: dict[str, float] | None = None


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
		self._event_hub = get_runtime_event_hub()

	def _publish_event(self, event_type: str, payload: dict[str, object] | None = None) -> None:
		self._event_hub.publish(event_type, payload=payload)

	def _log_turn_stage(self, stage: str, **extra: object) -> None:
		self._logger.info(f"[TURN] {stage}", extra={"request_id": get_request_id() or "unknown", **extra})

	def _log_stt_recovery(self, message: str, *, confidence: float | None = None) -> None:
		request_id = get_request_id() or "unknown"
		self._logger.info(
			message,
			extra={"request_id": request_id, "confidence": confidence},
		)

	def _log_stage(self, stage_name: str, event: str, **extra: object) -> None:
		"""Log a stage-level event with timing and request context."""
		request_id = get_request_id() or "unknown"
		elapsed_ms = extra.pop("elapsed_ms", None)
		self._logger.info(
			f"[STAGE] {stage_name}_{event}",
			extra={
				"request_id": request_id,
				"stage": stage_name,
				"event": event,
				"elapsed_ms": elapsed_ms,
				**extra,
			},
		)

	def _validate_wav_file(self, audio_path: Path) -> dict:
		"""Validate and extract WAV file properties.
		
		Returns dict with:
		- sample_rate: Hz
		- channels: count
		- duration_ms: milliseconds
		- bit_depth: bits
		- file_size: bytes
		"""
		if not audio_path.exists():
			raise ExternalServiceError(f"Audio file does not exist: {audio_path}")
		
		file_size = audio_path.stat().st_size
		if file_size < 44:
			raise ExternalServiceError(f"Audio file too small ({file_size} bytes), invalid WAV")
		
		try:
			with open(audio_path, 'rb') as f:
				# WAV header parsing (simplified WAV format check)
				riff_header = f.read(4)
				if riff_header != b'RIFF':
					raise ExternalServiceError("Not a valid WAV file (missing RIFF header)")
				
				f.seek(8)
				fmt_marker = f.read(4)
				if fmt_marker != b'WAVE':
					raise ExternalServiceError("Not a valid WAV file (missing WAVE marker)")
				
				# Find fmt chunk
				f.seek(12)
				chunk_id = f.read(4)
				while chunk_id and chunk_id != b'fmt ':
					chunk_size = struct.unpack('<I', f.read(4))[0]
					f.seek(f.tell() + chunk_size)
					chunk_id = f.read(4)
				
				if chunk_id != b'fmt ':
					raise ExternalServiceError("WAV fmt chunk not found")
				
				# Parse fmt chunk
				fmt_size = struct.unpack('<I', f.read(4))[0]
				audio_format = struct.unpack('<H', f.read(2))[0]
				channels = struct.unpack('<H', f.read(2))[0]
				sample_rate = struct.unpack('<I', f.read(4))[0]
				byte_rate = struct.unpack('<I', f.read(4))[0]
				block_align = struct.unpack('<H', f.read(2))[0]
				bit_depth = struct.unpack('<H', f.read(2))[0]
				
				if audio_format != 1:
					raise ExternalServiceError(f"WAV audio format {audio_format} not PCM (expected 1)")
				
				# Find data chunk to calculate duration
				f.seek(0)
				wav_data = f.read()
				data_idx = wav_data.find(b'data')
				if data_idx == -1:
					raise ExternalServiceError("WAV data chunk not found")
				
				data_size = struct.unpack('<I', wav_data[data_idx+4:data_idx+8])[0]
				duration_sec = data_size / (sample_rate * channels * bit_depth // 8)
				duration_ms = duration_sec * 1000
				
				return {
					'sample_rate': sample_rate,
					'channels': channels,
					'duration_ms': duration_ms,
					'bit_depth': bit_depth,
					'file_size': file_size,
					'audio_format': audio_format,
					'byte_rate': byte_rate,
					'block_align': block_align,
				}
		except Exception as e:
			if isinstance(e, ExternalServiceError):
				raise
			raise ExternalServiceError(f"Failed to parse WAV file: {e}") from e

	def _save_browser_audio(self, audio_data: str) -> Path:
		"""Save browser-captured audio from base64 to a WAV file."""
		try:
			request_id = get_request_id() or "unknown"
			t_start = time.time()
			
			# Decode base64 audio data
			audio_bytes = base64.b64decode(audio_data)
			
			# Create output file
			output_path = self._settings.audio_input_dir / f"browser_audio_{uuid.uuid4().hex}.wav"
			output_path.parent.mkdir(parents=True, exist_ok=True)
			
			# Write to file
			with open(output_path, 'wb') as f:
				f.write(audio_bytes)
			
			elapsed_ms = (time.time() - t_start) * 1000
			
			self._log_stage(
				"audio_capture",
				"browser_audio_saved",
				audio_path=str(output_path),
				file_size=len(audio_bytes),
				elapsed_ms=elapsed_ms,
			)
			return output_path
		except Exception as exc:
			raise ExternalServiceError(f"Failed to save browser audio data: {exc}") from exc

	def _compute_audio_forensics(self, audio_path: Path) -> dict:
		"""Compute forensic metrics for an audio file.

		Returns dict with sample_rate, channels, duration_ms, rms, peak, file_size, bit_depth
		"""
		try:
			info = sf.info(str(audio_path))
			sr = info.samplerate
			file_size = audio_path.stat().st_size
			data, _ = sf.read(str(audio_path), dtype='float32')
			if data is None:
				return {"sample_rate": sr, "channels": 0, "duration_ms": 0, "rms": 0.0, "peak": 0.0, "file_size": file_size}

			if data.ndim == 1:
				channels = 1
				samples = data
			else:
				channels = data.shape[1]
				# convert to mono for measurements by averaging channels
				samples = np.mean(data, axis=1)

			duration_ms = (len(samples) / float(sr)) * 1000.0
			rms = float(np.sqrt(np.mean(np.square(samples))))
			peak = float(np.max(np.abs(samples)))
			subtype = info.subtype or "UNKNOWN"
			bit_depth = 16
			if "PCM_16" in subtype.upper() or "PCM_S16" in subtype.upper():
				bit_depth = 16
			elif "PCM_24" in subtype.upper():
				bit_depth = 24
			elif "PCM_32" in subtype.upper():
				bit_depth = 32

			return {
				"sample_rate": sr,
				"channels": channels,
				"duration_ms": duration_ms,
				"rms": rms,
				"peak": peak,
				"file_size": file_size,
				"bit_depth": bit_depth,
			}
		except Exception as exc:
			raise ExternalServiceError(f"Failed to compute audio forensics: {exc}") from exc

	def _normalize_audio(self, audio_path: Path) -> Path:
		"""Normalize audio to mono PCM16 16000 Hz and return new file path."""
		try:
			request_id = get_request_id() or "unknown"
			out_dir = self._settings.audio_input_dir / "normalized"
			out_dir.mkdir(parents=True, exist_ok=True)
			out_path = out_dir / f"normalized_{uuid.uuid4().hex}.wav"

			# Read as float32
			data, sr = sf.read(str(audio_path), dtype='float32')

			# Make mono
			if data.ndim > 1:
				data = np.mean(data, axis=1)

			# Resample if needed
			target_sr = 16000
			if sr != target_sr:
				data = librosa.resample(data.astype('float32'), orig_sr=sr, target_sr=target_sr)
				sr = target_sr

			# Convert to PCM16
			int16 = np.clip(data * 32767.0, -32768, 32767).astype('int16')

			# Write file as PCM_16
			sf.write(str(out_path), int16, sr, subtype='PCM_16')
			return out_path
		except Exception as exc:
			raise ExternalServiceError(f"Failed to normalize audio: {exc}") from exc

	def _graceful_empty_turn_response(self, microphone_path: Path, *, playback: bool) -> VoiceTurnResult:
		self._publish_event(
			"assistant_response_completed",
			{"text": "I didn't catch that.", "playback_completed": False, "reason": "empty_transcript"},
		)
		self._publish_event("runtime_state_changed", {"state": "idle", "source": "assistant_service", "reason": "empty_transcript"})
		self._log_stt_recovery("[STT] empty hypothesis")
		self._log_stt_recovery("[STT] recovered gracefully")
		return VoiceTurnResult(
			transcript="",
			response_text="I didn't catch that.",
			speech_path=None,
			playback_completed=False,
			microphone_path=microphone_path,
		)

	async def process_voice_turn(
		self,
		*,
		capture_seconds: float | None = None,
		playback: bool = True,
		language: str | None = None,
		audio_data: str | None = None,
	) -> VoiceTurnResult:
		"""Run the full voice pipeline.

		Async is useful here because the method spends most of its time waiting
		on blocking work: microphone capture, subprocesses, and local network
		calls. Moving those operations to worker threads keeps FastAPI's event
		loop responsive without pretending the underlying work is truly async.
		"""
		request_id = get_request_id() or "unknown"
		turn_start = time.time()
		
		self._logger.info(
			f"[SERVICE] process_voice_turn started",
			extra={"request_id": request_id, "capture_seconds": capture_seconds, "playback": playback, "has_audio_data": audio_data is not None},
		)
		self._log_stage("pipeline", "start", has_audio_data=audio_data is not None)

		# Browser-captured audio must bypass the live microphone runtime.
		# The live runtime is only appropriate when the backend is owning capture.
		if audio_data is None and self._live_runtime is not None:
			try:
				self._logger.debug(f"[SERVICE] attempting live runtime", extra={"request_id": request_id})
				self._log_turn_stage("capture", mode="live_runtime")
				transcript, response_text, speech_path, playback_completed, microphone_path = await self._live_runtime.process_turn(
					capture_seconds=capture_seconds or self._settings.default_capture_seconds,
					language=language,
					playback=playback,
				)
				self._logger.info(
					f"[SERVICE] live runtime succeeded",
					extra={"request_id": request_id},
				)
				self._logger.info(
					f"[SERVICE] returning VoiceTurnResult from live_runtime",
					extra={"request_id": request_id, "has_transcript": len(transcript) > 0, "has_response": len(response_text) > 0},
				)
				result = VoiceTurnResult(
					transcript=transcript,
					response_text=response_text,
					speech_path=speech_path,
					playback_completed=playback_completed,
					microphone_path=microphone_path,
				)
				self._logger.info(
					f"[SERVICE] VoiceTurnResult created and about to return",
					extra={"request_id": request_id},
				)
				return result
			except (ExternalServiceError, VoicePipelineError) as exc:
				self._logger.warning(
					f"[SERVICE] live runtime turn failed; falling back to legacy voice pipeline: {str(exc)}",
					extra={"request_id": request_id, "error": str(exc)},
				)

		try:
			self._publish_event("runtime_state_changed", {"state": "listening", "source": "assistant_service", "reason": "capture_started"})
			self._publish_event("listening_started", {"capture_seconds": capture_seconds or self._settings.default_capture_seconds})
			self._log_turn_stage("capture", mode="legacy")
			
			# STEP 1: AUDIO CAPTURE / LOADING
			audio_capture_start = time.time()
			
			# Each blocking step is pushed into a worker thread. That keeps FastAPI's
			# event loop free while still letting us reuse simple synchronous code.
			async with track_latency_async("audio_capture", self._logger):
				if audio_data:
					# Use pre-recorded browser audio
					self._logger.info("[CAPTURE] using browser-provided audio data", extra={"request_id": request_id})
					microphone_path = await anyio.to_thread.run_sync(
						partial(self._save_browser_audio, audio_data)
					)
				else:
					# Capture from system microphone
					microphone_path = await anyio.to_thread.run_sync(
						partial(self._audio_manager.record_microphone, capture_seconds)
					)
			
			audio_capture_ms = (time.time() - audio_capture_start) * 1000
			
			# Validate the audio file before STT
			try:
				wav_props = self._validate_wav_file(microphone_path)
				self._log_stage(
					"audio",
					"validated",
					audio_path=str(microphone_path),
					sample_rate=wav_props['sample_rate'],
					channels=wav_props['channels'],
					duration_ms=wav_props['duration_ms'],
					bit_depth=wav_props['bit_depth'],
					file_size=wav_props['file_size'],
					elapsed_ms=audio_capture_ms,
				)

				# STEP 1.5: Audio forensics and deterministic normalization
				forensics = self._compute_audio_forensics(microphone_path)
				self._log_stage(
					"audio",
					"forensics",
					audio_path=str(microphone_path),
					**forensics,
				)

				# Normalize to mono PCM16 @ 16kHz for Whisper.cpp
				normalize_start = time.time()
				normalized_path = self._normalize_audio(microphone_path)
				normalize_ms = (time.time() - normalize_start) * 1000
				self._log_stage(
					"audio",
					"normalized",
					normalized_path=str(normalized_path),
					elapsed_ms=normalize_ms,
				)

				# Silence / low-volume detection
				if forensics.get("rms", 0) < 1e-4 or forensics.get("duration_ms", 0) < 200:
					self._log_stage("stt", "empty_audio_detected", rms=forensics.get("rms"), duration_ms=forensics.get("duration_ms"))
					return self._graceful_empty_turn_response(microphone_path, playback=playback)
			except ExternalServiceError as wav_err:
				self._log_stage("audio", "validation_failed", error=str(wav_err), elapsed_ms=audio_capture_ms)
				raise VoicePipelineError(f"Audio validation failed: {wav_err}") from wav_err
			
			self._publish_event("listening_finished", {"microphone_path": str(microphone_path)})
			self._publish_event("runtime_state_changed", {"state": "transcribing", "source": "assistant_service", "reason": "capture_complete"})
			self._log_turn_stage("stt", mode="legacy")
			
			# STEP 2: SPEECH-TO-TEXT WITH TIMEOUT
			stt_start = time.time()
			stt_timeout = min(self._settings.whisper_timeout_seconds, 60.0)  # Cap at 60s for responsive UI
			
			try:
				self._log_stage("stt", "started", timeout_seconds=stt_timeout)
				
				# Use asyncio timeout to prevent infinite hangs
				# Use the normalized file for transcription
				transcript = await asyncio.wait_for(
					anyio.to_thread.run_sync(
						partial(self._stt_service.transcribe, normalized_path, language=language)
					),
					timeout=stt_timeout,
				)
				
				stt_ms = (time.time() - stt_start) * 1000
				self._log_stage("stt", "completed", transcript_len=len(transcript), elapsed_ms=stt_ms)
				
			except asyncio.TimeoutError:
				stt_ms = (time.time() - stt_start) * 1000
				self._log_stage("stt", "timeout", timeout_seconds=stt_timeout, elapsed_ms=stt_ms)
				raise VoicePipelineError(f"STT timed out after {stt_timeout}s") from None
			except ExternalServiceError as stt_err:
				stt_ms = (time.time() - stt_start) * 1000
				self._log_stage("stt", "error", error=str(stt_err), elapsed_ms=stt_ms)
				raise
			
			if not transcript.strip():
				self._logger.debug(f"[SERVICE] empty transcript, returning graceful response", extra={"request_id": request_id})
				return self._graceful_empty_turn_response(microphone_path, playback=playback)
			
			self._publish_event("transcript_final", {"text": transcript})
			self._publish_event("runtime_state_changed", {"state": "thinking", "source": "assistant_service", "reason": "transcript_finalized"})
			self._log_turn_stage("llm", mode="legacy")
			
			# STEP 3: LOCAL LANGUAGE MODEL
			llm_start = time.time()
			self._log_stage("llm", "started")
			
			# The orchestration layer returns a structured response, but the voice
			# pipeline only needs the assistant text for TTS.
			response_text = ""
			async with track_latency_async("ai_orchestration", self._logger):
				async for chunk in self._ai_orchestration_service.stream_response(
					transcript,
					system_prompt=self._settings.ollama_system_prompt,
				):
					if chunk.delta:
						response_text = chunk.accumulated_text or f"{response_text}{chunk.delta}"
						self._publish_event("assistant_token", {"text": chunk.delta, "accumulated_text": response_text, "chunk_index": chunk.chunk_index})
			
			llm_ms = (time.time() - llm_start) * 1000
			self._log_stage("llm", "completed", response_len=len(response_text), elapsed_ms=llm_ms)
			
			self._publish_event("assistant_response_completed", {"text": response_text})
			self._publish_event("runtime_state_changed", {"state": "responding", "source": "assistant_service", "reason": "assistant_stream_complete"})
			self._log_turn_stage("tts", mode="legacy")
			
			# STEP 4: TEXT-TO-SPEECH
			tts_start = time.time()
			self._log_stage("tts", "started", response_len=len(response_text))
			
			# TTS is the last generation step before optional playback.
			async with track_latency_async("tts", self._logger):
				self._publish_event("speaking_started", {"text_length": len(response_text)})
				self._publish_event("runtime_state_changed", {"state": "speaking", "source": "assistant_service", "reason": "tts_started"})
				speech_path = await anyio.to_thread.run_sync(
					partial(self._tts_service.synthesize, response_text)
				)
			
			tts_ms = (time.time() - tts_start) * 1000
			self._log_stage("tts", "completed", speech_path=str(speech_path), elapsed_ms=tts_ms)

			playback_completed = False
			playback_start_ts = None
			playback_end_ts = None
			if playback:
				self._log_turn_stage("playback", mode="legacy")
				playback_start = time.time()
				playback_start_ts = playback_start - turn_start
				async with track_latency_async("audio_playback", self._logger):
					await anyio.to_thread.run_sync(partial(self._audio_manager.play_audio_file, speech_path))
				playback_ms = (time.time() - playback_start) * 1000
				playback_end_ts = (time.time() - turn_start)
				playback_completed = True
				self._log_stage("playback", "completed", elapsed_ms=playback_ms)
			
			self._publish_event("speaking_finished", {"completed": playback_completed})
			self._publish_event("runtime_state_changed", {"state": "idle", "source": "assistant_service", "reason": "turn_complete"})

			self._logger.debug(
				f"[SERVICE] creating VoiceTurnResult for return",
				extra={"request_id": request_id, "transcript_len": len(transcript), "response_len": len(response_text)},
			)
			
			# Calculate total time
			total_ms = (time.time() - turn_start) * 1000
			# Collect per-turn timings
			timings = {
				"capture_ms": float(audio_capture_ms),
				"normalize_ms": float(locals().get('normalize_ms', 0.0)),
				"stt_ms": float(locals().get('stt_ms', 0.0)),
				"llm_ms": float(locals().get('llm_ms', 0.0)),
				"tts_ms": float(locals().get('tts_ms', 0.0)),
				"playback_ms": float(locals().get('playback_ms', 0.0)),
				"total_ms": float(total_ms),
				"playback_start_ms": float(playback_start_ts) if playback_start_ts is not None else None,
				"playback_end_ms": float(playback_end_ts) if playback_end_ts is not None else None,
			}
			self._log_stage(
				"pipeline",
				"completed",
				transcript_len=len(transcript),
				response_len=len(response_text),
				total_ms=total_ms,
			)
			
			result = VoiceTurnResult(
				transcript=transcript,
				response_text=response_text,
				speech_path=speech_path,
				playback_completed=playback_completed,
				microphone_path=microphone_path,
				timings=timings,
			)
			self._logger.info(
				f"[SERVICE] VoiceTurnResult created, about to return from process_voice_turn",
				extra={"request_id": request_id, "has_result": result is not None},
			)
			return result
		except VoicePipelineError:
			self._logger.error(f"[SERVICE] VoicePipelineError raised, re-raising", extra={"request_id": request_id})
			raise
		except Exception as exc:  # noqa: BLE001 - normalize every pipeline failure
			self._logger.error(f"[SERVICE] Exception caught, wrapping as VoicePipelineError: {type(exc).__name__}", extra={"request_id": request_id})
			raise VoicePipelineError(f"Voice pipeline failed: {exc}") from exc

	def close(self) -> None:
		# The close hook keeps shutdown logic explicit even though the current
		# implementation does not hold long-lived device handles yet.
		if self._live_runtime is not None:
			return
		self._audio_manager.close()
