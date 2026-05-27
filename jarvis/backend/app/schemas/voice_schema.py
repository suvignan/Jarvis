"""Pydantic models for the voice pipeline.

Keeping request and response models in one place makes the API contract easy to
inspect and prevents route handlers from accepting ad-hoc dictionaries.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field


class VoiceTurnRequest(BaseModel):
	"""Request model for one microphone-to-response turn."""

	model_config = ConfigDict(extra="forbid")

	capture_seconds: float = Field(default=5.0, ge=1.0, le=60.0)
	playback: bool = True
	language: str | None = Field(default=None, min_length=1, max_length=16)
	audio_data: str | None = Field(default=None, description="Optional base64-encoded WAV audio data from browser capture")


class VoiceTurnResponse(BaseModel):
	"""Response returned after STT, LLM, and TTS have completed."""

	transcript: str
	response_text: str
	audio_path: str | None = None
	playback_completed: bool = False


class HealthResponse(BaseModel):
	"""Simple readiness payload for the health endpoint."""

	status: str = "ok"
	service: str = "jarvis-backend"
	version: str = "0.1.0"
	timestamp: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
