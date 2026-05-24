"""Lightweight conversation context management for the AI orchestration layer.

This module is intentionally small. It keeps recent chat history and an optional
summary per conversation so the orchestrator can stay stateless in its own
logic while still supporting multi-turn conversations.

This is not long-term memory, retrieval, or vector search. It is just a bounded
in-memory context window, which is the right tool for phase 2 because it keeps
the system easy to reason about and easy to replace later.
"""

from __future__ import annotations

from datetime import UTC, datetime
from threading import RLock
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.schemas.ai_response import AIChatMessage, AIMessageRole, AIRequestContext
from app.core.logger import get_logger


class ConversationContextState(BaseModel):
	"""One in-memory conversation record."""

	model_config = ConfigDict(extra="ignore")

	conversation_id: str
	messages: list[AIChatMessage] = Field(default_factory=list)
	summary: str | None = None
	last_request_id: str | None = None
	updated_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
	metadata: dict[str, Any] = Field(default_factory=dict)


class ConversationContextManager:
	"""Bounded conversation state for prompt construction.

	The manager keeps a small recent window of messages rather than trying to be
	a full memory system. That is intentional: the orchestrator only needs enough
	context to continue a conversation, not a database or retrieval framework.
	"""

	def __init__(self, *, max_messages: int = 12, logger=None) -> None:
		self._max_messages = max(2, max_messages)
		self._logger = logger or get_logger(self.__class__.__name__)
		self._lock = RLock()
		self._conversations: dict[str, ConversationContextState] = {}

	def get_history(self, conversation_id: str | None) -> tuple[AIChatMessage, ...]:
		"""Return a read-only copy of the recent message window."""

		if not conversation_id:
			return ()
		with self._lock:
			state = self._conversations.get(conversation_id)
			if not state:
				return ()
			return tuple(state.messages)

	def get_context_summary(self, conversation_id: str | None) -> str | None:
		"""Return the current conversation summary if one has been set."""

		if not conversation_id:
			return None
		with self._lock:
			state = self._conversations.get(conversation_id)
			return state.summary if state else None

	def record_turn(
		self,
		conversation_id: str | None,
		*,
		user_message: AIChatMessage,
		assistant_message: AIChatMessage,
		request_context: AIRequestContext,
	) -> None:
		"""Append one user/assistant turn and trim old messages if needed."""

		if not conversation_id:
			return

		with self._lock:
			state = self._conversations.get(conversation_id)
			if state is None:
				state = ConversationContextState(conversation_id=conversation_id)
				self._conversations[conversation_id] = state

			state.messages.extend((user_message, assistant_message))
			if len(state.messages) > self._max_messages:
				state.messages = state.messages[-self._max_messages :]
			state.last_request_id = request_context.request_id
			state.updated_at = datetime.now(tz=UTC)
			state.metadata = {**state.metadata, **request_context.metadata}
			self._logger.debug(
				"Conversation turn recorded",
				extra={
					"conversation_id": conversation_id,
					"request_id": request_context.request_id,
					"message_count": len(state.messages),
				},
			)

	def set_context_summary(self, conversation_id: str, summary: str | None) -> None:
		"""Store a short summary that can be re-used as prompt context later."""

		if not conversation_id:
			return
		with self._lock:
			state = self._conversations.get(conversation_id)
			if state is None:
				state = ConversationContextState(conversation_id=conversation_id)
				self._conversations[conversation_id] = state
			state.summary = summary.strip() if summary else None
			state.updated_at = datetime.now(tz=UTC)

	def clear(self, conversation_id: str) -> None:
		"""Delete a single conversation state entry."""

		with self._lock:
			self._conversations.pop(conversation_id, None)

	def clear_all(self) -> None:
		"""Reset the in-memory store.

		This is useful in tests or if the application wants to discard all
		volatile conversation state during a controlled shutdown.
		"""

		with self._lock:
			self._conversations.clear()

	def build_prompt_history(self, conversation_id: str | None) -> list[AIChatMessage]:
		"""Convenience helper for callers that want a mutable history list."""

		return list(self.get_history(conversation_id))

	def seed_summary_from_metadata(self, conversation_id: str | None, metadata: dict[str, Any]) -> None:
		"""Small helper for future summarizers that want to attach a summary later."""

		if not conversation_id:
			return
		summary = metadata.get("context_summary") or metadata.get("summary")
		if isinstance(summary, str) and summary.strip():
			self.set_context_summary(conversation_id, summary)
