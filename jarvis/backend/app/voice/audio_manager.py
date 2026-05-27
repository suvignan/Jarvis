"""Audio device lifecycle, microphone capture, and playback.

This file exists because audio hardware is its own infrastructure boundary.
Keeping it separate from STT, TTS, and orchestration makes it easier to swap
backends later and prevents low-level device details from leaking into the rest
of the pipeline.
"""

from __future__ import annotations

import uuid
import wave
from pathlib import Path

from app.core.config import AppSettings
from app.core.exceptions import ConfigurationError, ExternalServiceError
from app.core.logger import get_logger


class AudioManager:
	"""Own microphone recording and WAV playback.

	The capture method uses an optional ``sounddevice`` backend because Python's
	standard library cannot record from a microphone on Windows. Playback uses
	``winsound`` when available so the Piper output can be heard without adding
	more dependencies.
	"""

	def __init__(self, settings: AppSettings, logger=None) -> None:
		self._settings = settings
		self._logger = logger or get_logger(self.__class__.__name__)

	def record_microphone(self, duration_seconds: float | None = None, *, output_path: Path | None = None) -> Path:
		# Audio capture lives here so the STT service never has to know about
		# device access, sample rates, or temporary recording files.
		capture_seconds = duration_seconds or self._settings.default_capture_seconds
		if capture_seconds <= 0:
			raise ConfigurationError("Capture duration must be greater than zero")

		resolved_output_path = output_path or self._create_recording_path()
		resolved_output_path.parent.mkdir(parents=True, exist_ok=True)

		try:
			import sounddevice as sd  # type: ignore[import-not-found]
		except ModuleNotFoundError as exc:
			# The backend can still start without this optional package; only live
			# microphone capture is unavailable until the dependency is installed.
			raise ExternalServiceError(
				"Microphone capture requires the optional 'sounddevice' package. "
				"Install it to enable live voice input."
			) from exc

		try:
			with wave.open(str(resolved_output_path), "wb") as wave_file:
				wave_file.setnchannels(self._settings.audio_channels)
				wave_file.setsampwidth(2)
				wave_file.setframerate(self._settings.audio_sample_rate)

				def _write_frames(indata, _frames, _time, status) -> None:
					if status:
						self._logger.warning("Microphone capture status: %s", status)
					wave_file.writeframes(indata)

				with sd.RawInputStream(
					samplerate=self._settings.audio_sample_rate,
					channels=self._settings.audio_channels,
					dtype="int16",
					device=self._settings.microphone_device_index,
					callback=_write_frames,
				):
					sd.sleep(int(capture_seconds * 1000))
		except Exception as exc:  # noqa: BLE001 - converted into a single pipeline error
			raise ExternalServiceError(f"Microphone capture failed: {exc}") from exc

		return resolved_output_path

	def play_audio_file(self, audio_path: Path) -> None:
		# Playback is intentionally separate from synthesis so TTS remains a pure
		# file-generation step.
		if not audio_path.exists():
			raise ConfigurationError(f"Audio file does not exist: {audio_path}")
		if audio_path.suffix.lower() != ".wav":
			raise ConfigurationError("Playback currently expects a WAV file")

		try:
			import winsound
		except ModuleNotFoundError as exc:
			raise ExternalServiceError("Windows playback support is unavailable") from exc

		try:
			# Some Python/Windows builds do not expose SND_SYNC. PlaySound is
			# synchronous by default when SND_ASYNC is not set, so treat missing
			# SND_SYNC as 0 to preserve blocking playback semantics.
			sync_flag = getattr(winsound, "SND_SYNC", 0)
			winsound.PlaySound(str(audio_path), winsound.SND_FILENAME | sync_flag)
		except Exception as exc:  # noqa: BLE001 - playback errors are normalized here
			raise ExternalServiceError(f"Audio playback failed: {exc}") from exc

	def close(self) -> None:
		"""No persistent handles yet, but this keeps the lifecycle explicit."""

	def _create_recording_path(self) -> Path:
		return self._settings.audio_input_dir / f"mic_{uuid.uuid4().hex}.wav"
