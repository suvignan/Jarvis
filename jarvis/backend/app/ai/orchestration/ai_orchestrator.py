"""AI orchestration service for the local Ollama-backed assistant.

This is the coordination layer, not the transport layer. It decides which
prompt to use, which conversation context to include, when to call the
provider, and how to turn the provider output into a structured response.

That separation is the difference between a maintainable backend and a big
single-purpose chatbot function. The provider knows HTTP, the prompt manager
knows prompt composition, the parser knows response normalization, and this
service owns the flow between them.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.ai.config import AISettings
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.prompts.prompt_manager import PromptManager
from app.ai.observability.ai_observability import AIObservability
from app.ai.schemas.ai_response import AIChatMessage, AIMessageRole, AIRequestContext, AIResponse, AIStreamChunk
from app.ai.streaming.stream_handler import StreamHandler
from app.core.exceptions import ExternalServiceError
from app.core.logger import get_logger


class ResponseParserProtocol(Protocol):
	"""Minimal parser contract used by the orchestrator.

	The real parser implementation will live in the dedicated parser module.
	Keeping the contract small makes the orchestration layer easier to test and
	avoids coupling it to any one parser implementation.
	"""

	def parse_response(
		self,
		raw_response: dict[str, Any],
		*,
		request_context: AIRequestContext,
		lifecycle: "AIRequestLifecycle",
	) -> AIResponse:
		...

	def parse_stream_chunk(
		self,
		raw_chunk: dict[str, Any],
		*,
		request_context: AIRequestContext,
		chunk_index: int,
		accumulated_text: str,
	) -> AIStreamChunk:
		...


class ConversationContextManagerProtocol(Protocol):
	"""Minimal conversation context contract used by the orchestrator."""

	def get_history(self, conversation_id: str | None) -> Sequence[AIChatMessage]:
		...

	def get_context_summary(self, conversation_id: str | None) -> str | None:
		...

	def record_turn(
		self,
		conversation_id: str | None,
		*,
		user_message: AIChatMessage,
		assistant_message: AIChatMessage,
		request_context: AIRequestContext,
	) -> None:
		...


class AIRequestLifecycle(BaseModel):
	"""Lightweight request lifecycle record for logging and observability hooks."""

	model_config = ConfigDict(extra="ignore")

	request_id: str
	provider: str
	model: str
	stream: bool = False
	status: str = "running"
	started_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
	completed_at: datetime | None = None
	latency_ms: float | None = None
	prompt_message_count: int = 0
	history_message_count: int = 0
	metadata: dict[str, Any] = Field(default_factory=dict)

	def mark_completed(self, *, status: str = "completed") -> None:
		self.status = status
		self.completed_at = datetime.now(tz=UTC)
		self.latency_ms = (self.completed_at - self.started_at).total_seconds() * 1000

	def mark_failed(self, error: Exception) -> None:
		self.status = "failed"
		self.completed_at = datetime.now(tz=UTC)
		self.latency_ms = (self.completed_at - self.started_at).total_seconds() * 1000
		self.metadata = {**self.metadata, "error_type": error.__class__.__name__, "error": str(error)}

	def to_log_extra(self) -> dict[str, Any]:
		return {
			"request_id": self.request_id,
			"provider": self.provider,
			"model": self.model,
			"stream": self.stream,
			"status": self.status,
			"latency_ms": round(self.latency_ms, 2) if self.latency_ms is not None else None,
			"prompt_message_count": self.prompt_message_count,
			"history_message_count": self.history_message_count,
		}


class AIOrchestrationService:
	"""Coordinates prompt management, provider calls, parsing, and context storage."""

	def __init__(
		self,
		settings: AISettings,
		provider: OllamaProvider,
		prompt_manager: PromptManager,
		response_parser: ResponseParserProtocol,
		stream_handler: StreamHandler | None = None,
		observability: AIObservability | None = None,
		context_manager: ConversationContextManagerProtocol | None = None,
		logger=None,
	) -> None:
		self._settings = settings
		self._provider = provider
		self._prompt_manager = prompt_manager
		self._response_parser = response_parser
		self._stream_handler = stream_handler or StreamHandler()
		self._observability = observability or AIObservability()
		self._context_manager = context_manager
		self._logger = logger or get_logger(self.__class__.__name__)

	async def generate_response(
		self,
		user_text: str,
		*,
		request_context: AIRequestContext | None = None,
		conversation_id: str | None = None,
		session_id: str | None = None,
		history: Sequence[AIChatMessage] | None = None,
		prompt_profile: str | None = None,
		system_prompt: str | None = None,
		metadata: dict[str, Any] | None = None,
	) -> AIResponse:
		"""Run one full AI turn and return a normalized response object."""

		resolved_context = self._build_request_context(
			request_context,
			conversation_id=conversation_id,
			session_id=session_id,
			stream=False,
			metadata=metadata,
		)
		lifecycle = self._start_lifecycle(resolved_context, stream=False, metadata=metadata)
		self._observability.log_request_started(lifecycle)
		try:
			messages = self._build_messages(
				user_text,
				request_context=resolved_context,
				history=history,
				prompt_profile=prompt_profile,
				system_prompt=system_prompt,
			)
			async with self._observability.track_operation("ai.generate"):
				raw_response = await self._provider.generate(messages, request_context=resolved_context)
				response = self._response_parser.parse_response(
					raw_response,
					request_context=resolved_context,
					lifecycle=lifecycle,
				)
			lifecycle.mark_completed()
			self._observability.log_request_finished(
				lifecycle,
				response_length=len(response.content),
				finish_reason=response.finish_reason,
			)
			self._log_completion(lifecycle, response)
			self._record_turn(resolved_context, user_text, response.content)
			return response
		except Exception as exc:  # noqa: BLE001 - normalize all orchestration failures here
			lifecycle.mark_failed(exc)
			self._observability.log_request_failed(lifecycle, exc)
			self._logger.exception("AI request failed", extra=lifecycle.to_log_extra())
			raise ExternalServiceError(f"AI orchestration failed: {exc}") from exc

	async def stream_response(
		self,
		user_text: str,
		*,
		request_context: AIRequestContext | None = None,
		conversation_id: str | None = None,
		session_id: str | None = None,
		history: Sequence[AIChatMessage] | None = None,
		prompt_profile: str | None = None,
		system_prompt: str | None = None,
		metadata: dict[str, Any] | None = None,
	) -> AsyncIterator[AIStreamChunk]:
		"""Yield normalized stream chunks while keeping the event loop responsive."""

		resolved_context = self._build_request_context(
			request_context,
			conversation_id=conversation_id,
			session_id=session_id,
			stream=True,
			metadata=metadata,
		)
		lifecycle = self._start_lifecycle(resolved_context, stream=True, metadata=metadata)
		self._observability.log_request_started(lifecycle)
		messages = self._build_messages(
			user_text,
			request_context=resolved_context,
			history=history,
			prompt_profile=prompt_profile,
			system_prompt=system_prompt,
		)
		raw_stream = self._provider.stream(messages, request_context=resolved_context)
		accumulated_text = ""

		try:
			async with self._observability.track_operation("ai.stream"):
				async for chunk in self._stream_handler.normalize_stream(
					raw_stream,
					request_context=resolved_context,
					parser=self._response_parser,
				):
					accumulated_text = chunk.accumulated_text
					self._observability.log_stream_chunk(
						lifecycle,
						chunk.chunk_index,
						len(chunk.delta),
					)
					yield chunk
			lifecycle.mark_completed()
			self._observability.log_request_finished(
				lifecycle,
				response_length=len(accumulated_text),
				finish_reason="stream_complete",
			)
			self._logger.info("AI stream completed", extra=lifecycle.to_log_extra())
			if self._context_manager and resolved_context.conversation_id:
				self._store_turn(resolved_context, user_text, accumulated_text)
		except Exception as exc:  # noqa: BLE001 - keep stream failures visible and consistent
			lifecycle.mark_failed(exc)
			self._observability.log_request_failed(lifecycle, exc)
			self._logger.exception("AI stream failed", extra=lifecycle.to_log_extra())
			raise ExternalServiceError(f"AI streaming failed: {exc}") from exc

	def _build_messages(
		self,
		user_text: str,
		*,
		request_context: AIRequestContext,
		history: Sequence[AIChatMessage] | None,
		prompt_profile: str | None,
		system_prompt: str | None,
	) -> list[AIChatMessage]:
		conversation_history = self._resolve_history(request_context.conversation_id, history)
		context_summary = self._resolve_context_summary(request_context.conversation_id)
		messages = self._prompt_manager.build_messages(
			user_text,
			history=list(conversation_history),
			profile_name=prompt_profile,
			override_system_prompt=system_prompt,
			context_summary=context_summary,
		)
		self._logger.debug(
			"AI prompt prepared",
			extra={
				"request_id": request_context.request_id,
				"conversation_id": request_context.conversation_id,
				"message_count": len(messages),
			},
		)
		return messages

	def _build_request_context(
		self,
		request_context: AIRequestContext | None,
		*,
		conversation_id: str | None,
		session_id: str | None,
		stream: bool,
		metadata: dict[str, Any] | None,
	) -> AIRequestContext:
		base_context = request_context or AIRequestContext()
		merged_metadata = dict(base_context.metadata)
		if metadata:
			merged_metadata.update(metadata)
		return AIRequestContext(
			request_id=base_context.request_id or f"ai-{uuid.uuid4().hex[:12]}",
			session_id=session_id if session_id is not None else base_context.session_id,
			conversation_id=conversation_id if conversation_id is not None else base_context.conversation_id,
			stream=stream,
			model=base_context.model or self._provider.default_model,
			provider=base_context.provider or self._provider.provider_name,
			metadata=merged_metadata,
		)

	def _start_lifecycle(
		self,
		request_context: AIRequestContext,
		*,
		stream: bool,
		metadata: dict[str, Any] | None,
	) -> AIRequestLifecycle:
		return AIRequestLifecycle(
			request_id=request_context.request_id or f"ai-{uuid.uuid4().hex[:12]}",
			provider=request_context.provider or self._provider.provider_name,
			model=request_context.model or self._provider.default_model,
			stream=stream,
			metadata=metadata or request_context.metadata,
		)

	def _resolve_history(
		self,
		conversation_id: str | None,
		history: Sequence[AIChatMessage] | None,
	) -> Sequence[AIChatMessage]:
		if history is not None:
			return history
		if self._context_manager and conversation_id:
			return self._context_manager.get_history(conversation_id)
		return ()

	def _resolve_context_summary(self, conversation_id: str | None) -> str | None:
		if self._context_manager and conversation_id:
			return self._context_manager.get_context_summary(conversation_id)
		return None

	def _record_turn(
		self,
		request_context: AIRequestContext,
		user_text: str,
		assistant_text: str,
	) -> None:
		if not self._context_manager or not request_context.conversation_id:
			return
		self._context_manager.record_turn(
			request_context.conversation_id,
			user_message=AIChatMessage(role=AIMessageRole.USER, content=user_text),
			assistant_message=AIChatMessage(role=AIMessageRole.ASSISTANT, content=assistant_text),
			request_context=request_context,
		)

	def _store_turn(
		self,
		request_context: AIRequestContext,
		user_text: str,
		assistant_text: str,
	) -> None:
		# Streaming responses only know the final assistant text once the stream
		# ends, so this helper keeps the storage step in one place.
		self._record_turn(request_context, user_text, assistant_text)

	def _log_completion(self, lifecycle: AIRequestLifecycle, response: AIResponse) -> None:
		self._logger.info(
			"AI request completed",
			extra={
				**lifecycle.to_log_extra(),
				"response_length": len(response.content),
				"finish_reason": response.finish_reason,
			},
		)
