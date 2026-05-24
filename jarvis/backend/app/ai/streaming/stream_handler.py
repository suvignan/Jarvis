"""Streaming helpers for the AI orchestration layer.

This file exists so the orchestration service does not need to know the details
of chunk normalization. The provider yields raw payloads, the parser turns them
into typed chunk models, and this handler keeps the streaming loop small and
readable.

That separation matters for cancellation safety too. Streaming code should be
easy to stop, easy to observe, and easy to reuse for future transport layers.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol

from app.ai.schemas.ai_response import AIRequestContext, AIStreamChunk
from app.core.logger import get_logger


class StreamChunkParserProtocol(Protocol):
	"""Minimal parser contract required by the stream helper."""

	def parse_stream_chunk(
		self,
		raw_chunk: dict[str, Any],
		*,
		request_context: AIRequestContext,
		chunk_index: int,
		accumulated_text: str,
	) -> AIStreamChunk:
		...


class StreamHandler:
	"""Normalize raw provider stream output into structured chunks."""

	def __init__(self, logger=None) -> None:
		self._logger = logger or get_logger(self.__class__.__name__)

	async def normalize_stream(
		self,
		raw_stream: AsyncIterator[dict[str, Any]],
		*,
		request_context: AIRequestContext,
		parser: StreamChunkParserProtocol,
	) -> AsyncIterator[AIStreamChunk]:
		"""Yield parsed chunks while keeping stream state in one place."""

		accumulated_text = ""
		chunk_index = 0
		try:
			async for raw_chunk in raw_stream:
				chunk = parser.parse_stream_chunk(
					raw_chunk,
					request_context=request_context,
					chunk_index=chunk_index,
					accumulated_text=accumulated_text,
				)
				accumulated_text = chunk.accumulated_text
				chunk_index += 1
				yield chunk
				if chunk.done:
					break
		except Exception:  # noqa: BLE001 - allow upstream code to decide how to surface the failure
			self._logger.exception(
				"AI streaming normalization failed",
				extra={"request_id": request_context.request_id, "chunk_index": chunk_index},
			)
			raise

	async def collect_text(
		self,
		raw_stream: AsyncIterator[dict[str, Any]],
		*,
		request_context: AIRequestContext,
		parser: StreamChunkParserProtocol,
	) -> str:
		"""Convenience helper that consumes the stream and returns the final text."""

		final_text = ""
		async for chunk in self.normalize_stream(
			raw_stream,
			request_context=request_context,
			parser=parser,
		):
			final_text = chunk.accumulated_text
		return final_text
