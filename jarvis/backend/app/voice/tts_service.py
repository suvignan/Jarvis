"""Piper text-to-speech service.

Like the STT service, this file stays intentionally focused on a single job:
turn text into an audio file. The audio manager owns playback so synthesis can
remain infrastructure-only and easy to replace later.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

from app.core.config import AppSettings
from app.core.exceptions import ConfigurationError, ExternalServiceError
from app.core.logger import get_logger


class PiperTTSService:
	"""Call the Piper binary to synthesize speech into a WAV file."""

	def __init__(self, settings: AppSettings, logger=None) -> None:
		self._settings = settings
		self._logger = logger or get_logger(self.__class__.__name__)

	def synthesize(self, text: str, *, output_path: Path | None = None) -> Path:
		# Piper owns text-to-speech only; playback is handled elsewhere so each
		# service has one clear responsibility.
		if not text.strip():
			raise ConfigurationError("Cannot synthesize empty text")
		if not self._settings.piper_binary_path.exists():
			raise ConfigurationError(f"Piper binary does not exist: {self._settings.piper_binary_path}")
		if not self._settings.piper_model_path.exists():
			raise ConfigurationError(f"Piper model does not exist: {self._settings.piper_model_path}")

		resolved_output_path = output_path or self._settings.audio_output_dir / f"piper_{uuid.uuid4().hex}.wav"
		resolved_output_path.parent.mkdir(parents=True, exist_ok=True)

		command = [
			str(self._settings.piper_binary_path),
			"--model",
			str(self._settings.piper_model_path),
			"--output_file",
			str(resolved_output_path),
		]

		# Like STT, this stays blocking because the work is a subprocess call.
		if self._settings.piper_use_cuda:
			command.append("--cuda")

		command.extend(self._settings.piper_extra_args)

		try:
			completed = subprocess.run(
				command,
				input=text,
				capture_output=True,
				text=True,
				timeout=self._settings.piper_timeout_seconds,
				check=False,
			)
		except subprocess.TimeoutExpired as exc:
			raise ExternalServiceError(f"Piper timed out after {self._settings.piper_timeout_seconds}s") from exc
		except OSError as exc:
			raise ExternalServiceError(f"Failed to launch Piper: {exc}") from exc

		if completed.returncode != 0:
			stderr = completed.stderr.strip() or completed.stdout.strip()
			raise ExternalServiceError(f"Piper exited with code {completed.returncode}: {stderr}")

		if not resolved_output_path.exists():
			raise ExternalServiceError("Piper completed without creating an output file")

		return resolved_output_path
