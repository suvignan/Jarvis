"""Centralized AI configuration models for the orchestration layer.

This file exists so AI-specific settings do not sprawl across provider,
orchestrator, prompt, and startup code. The application already has a global
settings object for filesystem and platform configuration; this module adds a
focused AI configuration layer on top of that.

The benefit is practical, not cosmetic: the orchestrator can ask for a model
name, timeout, retry policy, or context limit from one typed object instead of
reaching into flat settings fields scattered across the codebase.
"""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import AppSettings


class AIModelSettings(BaseModel):
	"""Model and prompt defaults for the local assistant."""

	model_config = ConfigDict(extra="ignore")

	provider_name: str = "ollama"
	model_name: str = "llama3.2:3b-instruct"
	system_prompt: str = (
		"You are Jarvis, a concise local AI assistant. Answer clearly and keep "
		"responses short unless the user asks for detail."
	)


class AITimeoutSettings(BaseModel):
	"""Timeouts for AI requests, streaming, and startup probes."""

	model_config = ConfigDict(extra="ignore")

	request_seconds: float = Field(default=120.0, ge=1.0)
	stream_seconds: float = Field(default=120.0, ge=1.0)
	health_probe_seconds: float = Field(default=10.0, ge=1.0)
	warmup_seconds: float = Field(default=20.0, ge=1.0)


class AIRetrySettings(BaseModel):
	"""Retry policy for transient provider failures."""

	model_config = ConfigDict(extra="ignore")

	max_retries: int = Field(default=2, ge=0)
	initial_backoff_seconds: float = Field(default=0.5, ge=0.0)
	max_backoff_seconds: float = Field(default=4.0, ge=0.1)
	retry_status_codes: list[int] = Field(default_factory=lambda: [429, 500, 502, 503, 504])


class AIStreamingSettings(BaseModel):
	"""Streaming behavior and buffer limits."""

	model_config = ConfigDict(extra="ignore")

	chunk_buffer_size: int = Field(default=16, ge=1)
	enable_streaming: bool = True
	track_chunk_diagnostics: bool = True


class AIContextSettings(BaseModel):
	"""Bounded conversational context for prompt assembly."""

	model_config = ConfigDict(extra="ignore")

	max_messages: int = Field(default=12, ge=2)
	max_summary_chars: int = Field(default=800, ge=0)
	max_metadata_items: int = Field(default=16, ge=0)


class AIHealthSettings(BaseModel):
	"""Probe configuration for startup health verification."""

	model_config = ConfigDict(extra="ignore")

	check_provider: bool = True
	check_model_availability: bool = True
	perform_warmup: bool = True
	perform_sanity_inference: bool = True
	warmup_prompt: str = "Reply with the single word pong."
	minimum_model_name_length: int = Field(default=3, ge=1)


class AISettings(BaseModel):
	"""Aggregated AI settings used by the orchestration and provider layers."""

	model_config = ConfigDict(extra="ignore")

	base_url: str = "http://127.0.0.1:11434"
	model: AIModelSettings = Field(default_factory=AIModelSettings)
	timeouts: AITimeoutSettings = Field(default_factory=AITimeoutSettings)
	retries: AIRetrySettings = Field(default_factory=AIRetrySettings)
	streaming: AIStreamingSettings = Field(default_factory=AIStreamingSettings)
	context: AIContextSettings = Field(default_factory=AIContextSettings)
	health: AIHealthSettings = Field(default_factory=AIHealthSettings)
	metadata: dict[str, Any] = Field(default_factory=dict)

	@classmethod
	def from_app_settings(cls, settings: AppSettings) -> "AISettings":
		"""Build one typed AI settings object from the app-level configuration."""

		return cls(
			base_url=settings.ollama_base_url,
			model=AIModelSettings(
				provider_name="ollama",
				model_name=settings.ollama_model,
				system_prompt=settings.ollama_system_prompt,
			),
			timeouts=AITimeoutSettings(
				request_seconds=settings.ollama_timeout_seconds,
				stream_seconds=settings.ollama_timeout_seconds,
				health_probe_seconds=float(os.getenv("OLLAMA_HEALTH_PROBE_SECONDS", "10")),
				warmup_seconds=float(os.getenv("OLLAMA_WARMUP_SECONDS", "20")),
			),
			retries=AIRetrySettings(max_retries=settings.ollama_max_retries),
			streaming=AIStreamingSettings(
				chunk_buffer_size=int(os.getenv("AI_STREAM_BUFFER_SIZE", "16")),
				enable_streaming=True,
				track_chunk_diagnostics=True,
			),
			context=AIContextSettings(
				max_messages=int(os.getenv("AI_CONTEXT_MAX_MESSAGES", "12")),
				max_summary_chars=int(os.getenv("AI_CONTEXT_MAX_SUMMARY_CHARS", "800")),
				max_metadata_items=int(os.getenv("AI_CONTEXT_MAX_METADATA_ITEMS", "16")),
			),
			health=AIHealthSettings(
				check_provider=os.getenv("AI_HEALTH_CHECK_PROVIDER", "true").strip().lower() in {"1", "true", "yes", "on"},
				check_model_availability=os.getenv("AI_HEALTH_CHECK_MODEL", "true").strip().lower() in {"1", "true", "yes", "on"},
				perform_warmup=os.getenv("AI_HEALTH_WARMUP", "true").strip().lower() in {"1", "true", "yes", "on"},
				perform_sanity_inference=os.getenv("AI_HEALTH_SANITY", "true").strip().lower() in {"1", "true", "yes", "on"},
				warmup_prompt=os.getenv("AI_WARMUP_PROMPT", "Reply with the single word pong."),
			),
		)

	@property
	def provider_name(self) -> str:
		return self.model.provider_name

	@property
	def model_name(self) -> str:
		return self.model.model_name

	@property
	def system_prompt(self) -> str:
		return self.model.system_prompt

	@property
	def request_timeout_seconds(self) -> float:
		return self.timeouts.request_seconds

	@property
	def stream_timeout_seconds(self) -> float:
		return self.timeouts.stream_seconds

	@property
	def max_retries(self) -> int:
		return self.retries.max_retries

	@property
	def max_context_messages(self) -> int:
		return self.context.max_messages
