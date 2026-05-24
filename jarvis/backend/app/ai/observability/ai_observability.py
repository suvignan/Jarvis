"""Observability helpers for the AI orchestration layer.

This module does not replace the existing project-wide latency tracker. It
adapts it for AI-specific request lifecycles so the orchestration layer can log
consistent request start, completion, streaming, and failure events without
duplicating telemetry code.

That keeps observability lightweight: the AI stack gets useful logs and latency
scopes, but the implementation stays small enough for beginners to follow.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Protocol

from app.core.logger import get_logger
from app.utils.latency_tracker import track_latency_async


class AIRequestLifecycleLike(Protocol):
	"""Small lifecycle contract used for logging and latency scoping."""

	request_id: str
	provider: str
	model: str
	stream: bool
	latency_ms: float | None
	prompt_message_count: int
	history_message_count: int

	def to_log_extra(self) -> dict[str, Any]:
		...


class AIObservability:
	"""Tiny observability adapter for AI request flows."""

	def __init__(self, logger=None) -> None:
		self._logger = logger or get_logger(self.__class__.__name__)

	def log_request_started(self, lifecycle: AIRequestLifecycleLike) -> None:
		"""Log one AI request at the start of processing."""

		self._logger.info("AI request started", extra=lifecycle.to_log_extra())

	def log_request_finished(
		self,
		lifecycle: AIRequestLifecycleLike,
		*,
		response_length: int | None = None,
		finish_reason: str | None = None,
	) -> None:
		"""Log successful completion with a small amount of useful metadata."""

		payload = lifecycle.to_log_extra()
		payload["response_length"] = response_length
		payload["finish_reason"] = finish_reason
		self._logger.info("AI request finished", extra=payload)

	def log_request_failed(self, lifecycle: AIRequestLifecycleLike, error: Exception) -> None:
		"""Log failures with the request id still attached."""

		self._logger.exception(
			"AI request failed",
			extra={**lifecycle.to_log_extra(), "error_type": error.__class__.__name__, "error": str(error)},
		)

	def log_stream_chunk(self, lifecycle: AIRequestLifecycleLike, chunk_index: int, chunk_length: int) -> None:
		"""Optional debug log for stream inspection without overwhelming normal logs."""

		self._logger.debug(
			"AI stream chunk",
			extra={**lifecycle.to_log_extra(), "chunk_index": chunk_index, "chunk_length": chunk_length},
		)

	@asynccontextmanager
	async def track_operation(self, operation_name: str) -> AsyncIterator[None]:
		"""Wrap AI work in the shared request latency tracker."""

		async with track_latency_async(operation_name, self._logger):
			yield
