"""Whisper.cpp transcription service with comprehensive dependency validation.

The service is intentionally narrow: it converts audio files into text and
nothing else. The orchestration layer decides when microphone capture happens,
when transcription runs, and what to do with the resulting text.

ARCHITECTURE NOTE: Dependency validation happens at __init__, not at call time.
This is the "fail-fast" principle for infrastructure: we want to know about
missing binaries, incorrect paths, and executable permission issues at startup,
not when the user first tries to transcribe. Runtime is too late for catching
infrastructure problems - the user experience suffers.

AI systems depend heavily on external binaries (Whisper.cpp, Piper, etc.) in
ways that typical Python services do not. Unlike a web server that can start
without all dependencies, a voice assistant is fundamentally broken without its
binaries. Therefore, comprehensive startup validation is not overcautious - it's
essential for production reliability.
"""

from __future__ import annotations

import os
import re
import subprocess
import uuid
from pathlib import Path

from app.core.config import AppSettings
from app.core.exceptions import ConfigurationError, ExternalServiceError
from app.core.logger import get_logger


class WhisperCppSTTService:
	"""Call the Whisper.cpp binary and turn its output into plain text.
	
	This service owns several responsibilities:
	1. Whisper.cpp binary existence and executability validation
	2. Whisper model availability validation
	3. Subprocess execution and error handling
	4. Audio transcription orchestration
	5. Output normalization and parsing
	
	Because these are critical infrastructure dependencies, validation happens
	at initialization time, not on-demand. This provides fail-fast semantics.
	"""

	def __init__(self, settings: AppSettings, logger=None) -> None:
		self._settings = settings
		self._logger = logger or get_logger(self.__class__.__name__)
		
		# Validate the entire environment at initialization.
		# This ensures we fail fast if prerequisites aren't met.
		self._validate_environment()

	def transcribe(self, audio_path: Path, *, language: str | None = None) -> str:
		"""Transcribe an audio file to text using Whisper.cpp.
		
		Because environment validation happens at __init__, we can assume the
		binary and model are available. Runtime checks here are for per-request
		validation (audio file existence, format validation, etc.).
		"""
		# These checks happen here because this service owns the transcription
		# boundary and can fail fast before launching a subprocess.
		if not audio_path.exists():
			raise ConfigurationError(f"Audio file does not exist: {audio_path}")

		output_prefix = self._settings.audio_output_dir / f"whisper_{audio_path.stem}_{uuid.uuid4().hex}"
		command = [
			str(self._settings.whisper_binary_path),
			"-m",
			str(self._settings.whisper_model_path),
			"-f",
			str(audio_path),
			"-otxt",
			"-of",
			str(output_prefix),
		]

		# Command-line tools are blocking by nature, so we keep this synchronous and
		# let the orchestration layer move it off the event loop when needed.
		chosen_language = language or self._settings.whisper_language
		if chosen_language:
			command.extend(["-l", chosen_language])

		if self._settings.whisper_use_gpu:
			command.append("--gpu")

		command.extend(self._settings.whisper_extra_args)

		try:
			completed = subprocess.run(
				command,
				capture_output=True,
				text=True,
				timeout=self._settings.whisper_timeout_seconds,
				check=False,
			)
		except subprocess.TimeoutExpired as exc:
			raise ExternalServiceError(f"Whisper.cpp timed out after {self._settings.whisper_timeout_seconds}s") from exc
		except OSError as exc:
			raise ExternalServiceError(f"Failed to launch Whisper.cpp: {exc}") from exc

		if completed.returncode != 0:
			stderr = completed.stderr.strip() or completed.stdout.strip()
			raise ExternalServiceError(f"Whisper.cpp exited with code {completed.returncode}: {stderr}")

		transcript_file = output_prefix.with_suffix(".txt")
		raw_transcript = transcript_file.read_text(encoding="utf-8", errors="replace") if transcript_file.exists() else completed.stdout
		transcript = self._normalize_transcript(raw_transcript)
		if not transcript:
			raise ExternalServiceError("Whisper.cpp did not produce any transcript text")
		return transcript

	def _validate_environment(self) -> None:
		"""Comprehensive startup validation of Whisper.cpp infrastructure.
		
		This method is called at __init__ to ensure all dependencies are met
		before any transcription is attempted. It checks:
		
		1. Binary path exists and has correct extension (.exe on Windows)
		2. Binary is a file, not a directory
		3. Binary is executable (on Unix-like systems)
		4. Model file exists
		5. Model file is actually a file
		6. Binary responds to a basic command (--help or --version)
		
		If any check fails, we raise a detailed ConfigurationError with:
		- What failed
		- Expected path/condition
		- Likely cause
		- Suggested fix
		
		This upfront validation prevents confusing errors later when the user
		tries to transcribe and the binary is missing or misconfigured.
		"""
		self._logger.info("Validating Whisper.cpp environment...")
		
		try:
			self._validate_binary_path()
			self._validate_binary_executable()
			self._validate_binary_responds()
			self._validate_model_path()
			self._validate_output_directories()
			self._logger.info("✓ Whisper.cpp environment validation passed")
		except ConfigurationError:
			# Re-raise ConfigurationErrors from sub-validators
			raise
		except Exception as exc:
			# Catch any unexpected errors during validation
			raise ConfigurationError(
				f"Unexpected error during Whisper.cpp validation: {exc}"
			) from exc

	def _validate_binary_path(self) -> None:
		"""Validate that the Whisper.cpp binary path is correctly configured.
		
		On Windows, binaries must have the .exe extension. This is stricter than
		strictly necessary (Windows can sometimes find executables without .exe),
		but it catches configuration errors early and makes the system more
		portable.
		
		Example Windows mistake:
		  Configured: C:\\path\\whisper-cli
		  Should be:  C:\\path\\whisper-cli.exe
		"""
		binary_path = self._settings.whisper_binary_path
		
		# Check if path exists at all
		if not binary_path.exists():
			self._logger.error(f"Whisper.cpp binary not found: {binary_path}")
			raise ConfigurationError(
				f"""Whisper.cpp binary not found at configured path:
				
  {binary_path}

Expected:
  Compiled whisper.cpp executable

Identifier:
  Whisper.cpp binary (whisper-cli or whisper-cli.exe)

Suggested fixes:
  1. Build whisper.cpp from source:
     git clone https://github.com/ggerganov/whisper.cpp
     cd whisper.cpp
     make
  
  2. Update WHISPER_BINARY_PATH environment variable if you built it elsewhere:
     export WHISPER_BINARY_PATH=/path/to/whisper-cli (Linux/macOS)
     set WHISPER_BINARY_PATH=C:\\path\\to\\whisper-cli.exe (Windows)
  
  3. On Windows, ensure binary has .exe extension (not just "whisper-cli")

Current configuration:
  WHISPER_BINARY_PATH={binary_path}
  Backend root: {self._settings.backend_root}"""
			)
		
		# Check if it's actually a file, not a directory
		if not binary_path.is_file():
			self._logger.error(f"Whisper.cpp binary path is not a file: {binary_path}")
			raise ConfigurationError(
				f"""Whisper.cpp binary path exists but is not a file:
				
  {binary_path}
  
This is typically a directory when it should be whisper-cli or whisper-cli.exe.

Suggested fix:
  If you built whisper.cpp, the binary should be at:
  {binary_path.parent / 'whisper-cli.exe' if os.name == 'nt' else binary_path.parent / 'whisper-cli'}"""
			)
		
		# Windows-specific: check for .exe extension
		if os.name == "nt" and not binary_path.suffix.lower() == ".exe":
			self._logger.warning(
				f"Whisper.cpp binary on Windows should have .exe extension: {binary_path}"
			)
			# This is a warning, not an error, because Windows can sometimes work
			# without it, but it's better to catch the misconfiguration early

	def _validate_binary_executable(self) -> None:
		"""Validate that the Whisper.cpp binary has execute permissions.
		
		On Unix-like systems (Linux, macOS), execute permissions matter. If you
		download or copy a binary, it might not be marked as executable.
		
		Example Unix mistake:
		  $ ls -la whisper-cli
		  -rw-r--r-- ...  (no 'x' = not executable)
		  
		Windows doesn't check execute permissions on files, so this is mainly
		for Unix-like systems, but we still check for clarity.
		"""
		binary_path = self._settings.whisper_binary_path
		
		# On Unix-like systems, check execute permissions
		if os.name != "nt":
			if not os.access(binary_path, os.X_OK):
				self._logger.error(f"Whisper.cpp binary is not executable: {binary_path}")
				raise ConfigurationError(
					f"""Whisper.cpp binary exists but is not executable:
					
  {binary_path}
  
On Linux/macOS, binaries need execute permissions.

Suggested fix:
  chmod +x {binary_path}
  
Or rebuild from source:
  cd whisper.cpp
  make"""
				)
		else:
			# On Windows, just verify it's readable
			if not os.access(binary_path, os.R_OK):
				raise ConfigurationError(
					f"Whisper.cpp binary exists but is not readable: {binary_path}"
				)

	def _validate_binary_responds(self) -> None:
		"""Validate that the Whisper.cpp binary actually works.
		
		This is the real proof that the binary is valid and can be executed.
		We run "whisper-cli --help" to verify the binary can start and respond.
		
		This catches configuration errors that Path.exists() and execute
		permission checks would miss:
		- Binary is compiled for wrong architecture (arm64 vs x86_64)
		- Binary is corrupted or incomplete
		- Binary has missing dependencies (e.g., GLIBC versions on Linux)
		
		This is a subprocess call, but with quick timeout and minimal overhead.
		"""
		binary_path = self._settings.whisper_binary_path
		
		try:
			# Try to get help output from the binary
			# This verifies the binary can actually execute and respond
			result = subprocess.run(
				[str(binary_path), "--help"],
				capture_output=True,
				text=True,
				timeout=5,
				check=False,
			)
			
			# Check if the binary responded (exit code 0 or -1 for help)
			# Some binaries return non-zero for --help, so we just check it didn't crash
			if result.returncode > 127:
				# Exit codes > 127 indicate signal termination (segfault, etc.)
				self._logger.error(
					f"Whisper.cpp binary crashed or is not executable: "
					f"exit code {result.returncode}"
				)
				raise ConfigurationError(
					f"""Whisper.cpp binary crashed when invoked:
					
  {binary_path} --help
  Exit code: {result.returncode}
  
This suggests:
  1. Binary is compiled for wrong architecture (e.g., arm64 on x86_64)
  2. Binary is corrupted
  3. Missing system dependencies
  
Suggested fixes:
  1. Verify your CPU architecture matches the binary:
     uname -m (on Linux/macOS)
     wmic OS get OSArchitecture (on Windows)
  
  2. Rebuild from source:
     cd whisper.cpp
     make clean
     make"""
				)
		except subprocess.TimeoutExpired:
			self._logger.error("Whisper.cpp binary timed out on --help")
			raise ConfigurationError(
				f"Whisper.cpp binary is hanging or very slow: {binary_path}"
			)
		except OSError as exc:
			# OSError includes FileNotFoundError, PermissionError, etc.
			self._logger.error(f"Cannot execute Whisper.cpp binary: {exc}")
			raise ConfigurationError(
				f"Cannot execute Whisper.cpp binary: {exc}\n\n"
				f"This typically means:\n"
				f"1. Path is incorrect: {binary_path}\n"
				f"2. File doesn't exist (shouldn't happen, we checked earlier)\n"
				f"3. No execute permissions on Unix-like systems"
			) from exc

	def _validate_model_path(self) -> None:
		"""Validate that the Whisper model file exists and is readable.
		
		Whisper models are large files (typically 140MB for 'base' model).
		They're loaded entirely into memory, so existence is critical.
		
		Common issue: User has the path configured but forgot to download
		the model file to that location.
		"""
		model_path = self._settings.whisper_model_path
		
		if not model_path.exists():
			self._logger.error(f"Whisper model not found: {model_path}")
			raise ConfigurationError(
				f"""Whisper model file not found:
				
  {model_path}
  
Models are not included by default and must be downloaded.

Suggested fix:
  1. Run the setup script:
     python jarvis/backend/scripts/download_models.py
  
  2. Or manually download:
     mkdir -p {model_path.parent}
     Download base model from:
     https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin
     Place it at: {model_path}
  
  3. Or configure a different model via environment:
     export WHISPER_MODEL_PATH=/path/to/your/model.bin"""
			)
		
		if not model_path.is_file():
			self._logger.error(f"Whisper model path is not a file: {model_path}")
			raise ConfigurationError(
				f"Whisper model path exists but is not a file: {model_path}"
			)
		
		# Check if file is readable
		if not os.access(model_path, os.R_OK):
			self._logger.error(f"Whisper model is not readable: {model_path}")
			raise ConfigurationError(
				f"Whisper model file is not readable: {model_path}"
			)
		
		# Log the model file size for diagnostics
		model_size_mb = model_path.stat().st_size / (1024 * 1024)
		self._logger.info(f"✓ Whisper model found: {model_path} ({model_size_mb:.1f} MB)")

	def _validate_output_directories(self) -> None:
		"""Validate that output directories exist and are writable.
		
		Whisper.cpp writes transcription output to a file. We need to ensure
		that the directory exists and we can write to it.
		"""
		output_dir = self._settings.audio_output_dir
		
		# Create output directory if it doesn't exist
		try:
			output_dir.mkdir(parents=True, exist_ok=True)
			self._logger.info(f"✓ Audio output directory: {output_dir}")
		except OSError as exc:
			self._logger.error(f"Cannot create output directory: {output_dir}")
			raise ConfigurationError(
				f"Cannot create audio output directory:\n\n"
				f"  {output_dir}\n\n"
				f"Error: {exc}"
			) from exc
		
		# Test if directory is writable
		test_file = output_dir / ".jarvis_write_test"
		try:
			test_file.write_text("test")
			test_file.unlink()
		except OSError as exc:
			self._logger.error(f"Output directory is not writable: {output_dir}")
			raise ConfigurationError(
				f"Audio output directory is not writable:\n\n"
				f"  {output_dir}\n\n"
				f"Error: {exc}\n\n"
				f"This might be a permissions issue or disk space issue."
			) from exc

	def _normalize_transcript(self, raw_text: str) -> str:
		# Whisper.cpp output is not always clean prose, so this strips timing
		# markers and folds the lines into one assistant-friendly sentence.
		cleaned_lines: list[str] = []
		for line in raw_text.splitlines():
			stripped = line.strip()
			if not stripped:
				continue
			stripped = re.sub(
				r"^\[(?:\d{2}:)?\d{2}:\d{2}(?:\.\d+)?\s*-->\s*(?:\d{2}:)?\d{2}:\d{2}(?:\.\d+)?\]\s*",
				"",
				stripped,
			)
			cleaned_lines.append(stripped)
		return " ".join(cleaned_lines).strip()
