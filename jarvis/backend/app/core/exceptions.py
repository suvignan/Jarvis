"""Custom exceptions keep the backend's failure modes explicit.

This file exists so the orchestration layer can distinguish between local
configuration problems, external service failures, and pipeline-level errors
without turning every exception into a generic ``RuntimeError``.
"""


class JarvisError(Exception):
	"""Base class for application-specific errors."""


class ConfigurationError(JarvisError):
	"""Raised when settings or model paths are invalid."""


class ExternalServiceError(JarvisError):
	"""Raised when Ollama, Whisper.cpp, Piper, or audio backends fail."""


class VoicePipelineError(JarvisError):
	"""Raised when the end-to-end voice pipeline cannot complete."""
