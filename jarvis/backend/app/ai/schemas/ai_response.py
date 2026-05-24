"""Structured AI response models used across the orchestration layer.

This file defines the shared data contracts that move between the provider
client, response parser, orchestrator, and HTTP layer. Keeping these contracts
typed and centralized prevents the rest of the codebase from depending on
ad-hoc dictionaries or provider-specific payload shapes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AIMessageRole(StrEnum):
	"""Standard chat roles supported by the lightweight conversation stack."""

	SYSTEM = "system"
	USER = "user"
	ASSISTANT = "assistant"
	TOOL = "tool"


class AIChatMessage(BaseModel):
	"""One chat message passed into the provider payload.

	This model is intentionally small so prompt management and context assembly
	can stay readable. The provider layer translates it into Ollama's wire
	format without the rest of the application knowing that detail.
	"""

	model_config = ConfigDict(extra="forbid")

	role: AIMessageRole
	content: str = Field(min_length=1)


class AIUsageStats(BaseModel):
	"""Token accounting returned by providers when available."""

	model_config = ConfigDict(extra="ignore")

	prompt_tokens: int | None = Field(default=None, ge=0)
	completion_tokens: int | None = Field(default=None, ge=0)
	total_tokens: int | None = Field(default=None, ge=0)


class AIRequestContext(BaseModel):
	"""Minimal request metadata carried through the orchestration layer.

	This is not a full tracing system. It simply gives the AI stack enough
	context to correlate logs, track streaming state, and keep future extensions
	from needing to invent their own request envelope.
	"""

	model_config = ConfigDict(extra="ignore")

	request_id: str | None = None
	session_id: str | None = None
	conversation_id: str | None = None
	stream: bool = False
	model: str | None = None
	provider: str | None = None
	metadata: dict[str, Any] = Field(default_factory=dict)


class AIResponse(BaseModel):
	"""Normalized response returned by orchestration and parsing layers."""

	model_config = ConfigDict(extra="ignore")

	request_id: str | None = None
	provider: str = "ollama"
	model: str
	content: str
	raw_content: str | None = None
	parsed_content: dict[str, Any] | None = None
	finish_reason: str | None = None
	usage: AIUsageStats | None = None
	context_message_count: int = 0
	streamed: bool = False
	created_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
	completed_at: datetime | None = None
	latency_ms: float | None = Field(default=None, ge=0)
	metadata: dict[str, Any] = Field(default_factory=dict)

	@property
	def text(self) -> str:
		"""Compatibility alias for call sites that prefer response-text wording."""

		return self.content

	@property
	def is_complete(self) -> bool:
		"""A small convenience flag for orchestration and tests."""

		return self.completed_at is not None or bool(self.content)


class AIStreamChunk(BaseModel):
	"""One streaming delta emitted while a response is being generated.

	Streaming is cancellation-sensitive, so the chunk shape stays simple: a
	caller can append ``delta`` to an accumulator and use ``done`` to stop.
	"""

	model_config = ConfigDict(extra="ignore")

	request_id: str | None = None
	provider: str = "ollama"
	model: str | None = None
	chunk_index: int = Field(default=0, ge=0)
	delta: str = ""
	accumulated_text: str = ""
	done: bool = False
	finish_reason: str | None = None
	created_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
	metadata: dict[str, Any] = Field(default_factory=dict)
