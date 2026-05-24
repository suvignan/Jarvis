"""Response parsing for the AI orchestration layer.

The parser is the normalization boundary between provider payloads and the rest
of the backend. Provider responses are not the same thing as application
responses, so this file converts Ollama's raw JSON into the stable typed models
used by the orchestrator and downstream services.

Keeping that normalization here is important. The orchestrator should not need
to know the exact keys returned by Ollama, and future providers should only
need a new parser implementation instead of a full application rewrite.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Protocol

from app.ai.schemas.ai_response import AIRequestContext, AIResponse, AIStreamChunk, AIUsageStats
from app.core.logger import get_logger


class AIRequestLifecycleLike(Protocol):
	"""Small subset of lifecycle fields needed by the parser."""

	request_id: str
	provider: str
	model: str
	stream: bool
	latency_ms: float | None
	history_message_count: int
	prompt_message_count: int
	metadata: dict[str, Any]


class ResponseParser:
	"""Convert raw provider data into the shared AI response models."""

	def __init__(self, logger=None) -> None:
		self._logger = logger or get_logger(self.__class__.__name__)

	def parse_response(
		self,
		raw_response: dict[str, Any],
		*,
		request_context: AIRequestContext,
		lifecycle: AIRequestLifecycleLike,
	) -> AIResponse:
		"""Normalize a complete provider response into ``AIResponse``."""

		content = self._extract_message_text(raw_response)
		parsed_content = self._maybe_parse_structured_content(content)
		model_name = str(raw_response.get("model") or request_context.model or lifecycle.model)
		provider_name = str(request_context.provider or lifecycle.provider or "ollama")
		metadata = self._extract_metadata(raw_response)
		response = AIResponse(
			request_id=request_context.request_id or lifecycle.request_id,
			provider=provider_name,
			model=model_name,
			content=content,
			raw_content=json.dumps(raw_response, ensure_ascii=True),
			parsed_content=parsed_content,
			finish_reason=str(raw_response.get("done_reason") or raw_response.get("finish_reason") or "" ) or None,
			usage=self._extract_usage(raw_response),
			context_message_count=lifecycle.history_message_count,
			streamed=bool(lifecycle.stream),
			completed_at=datetime.now(tz=UTC),
			latency_ms=lifecycle.latency_ms,
			metadata=metadata,
		)
		self._logger.debug(
			"AI response parsed",
			extra={
				"request_id": response.request_id,
				"provider": response.provider,
				"model": response.model,
				"streamed": response.streamed,
				"has_structured_content": response.parsed_content is not None,
			},
		)
		return response

	def parse_stream_chunk(
		self,
		raw_chunk: dict[str, Any],
		*,
		request_context: AIRequestContext,
		chunk_index: int,
		accumulated_text: str,
	) -> AIStreamChunk:
		"""Normalize one raw stream payload into a stable chunk model."""

		delta = str(raw_chunk.get("delta", ""))
		accumulated_value = str(raw_chunk.get("accumulated_text") or accumulated_text)
		model_name = str(raw_chunk.get("model") or request_context.model or "")
		provider_name = str(raw_chunk.get("provider") or request_context.provider or "ollama")
		metadata = self._extract_stream_metadata(raw_chunk)
		chunk = AIStreamChunk(
			request_id=request_context.request_id,
			provider=provider_name,
			model=model_name or None,
			chunk_index=chunk_index,
			delta=delta,
			accumulated_text=accumulated_value,
			done=bool(raw_chunk.get("done")),
			finish_reason=str(raw_chunk.get("finish_reason") or raw_chunk.get("done_reason") or "") or None,
			metadata=metadata,
		)
		return chunk

	def _extract_message_text(self, raw_response: Mapping[str, Any]) -> str:
		"""Handle the common Ollama message shapes without overfitting to one version."""

		message = raw_response.get("message") or {}
		if isinstance(message, Mapping):
			content = message.get("content", "")
			if content:
				return str(content).strip()

		if raw_response.get("response"):
			return str(raw_response["response"]).strip()

		raise ValueError("Provider response did not contain text content")

	def _maybe_parse_structured_content(self, content: str) -> dict[str, Any] | None:
		"""Try to parse model output as JSON when the assistant returns structured data.

		This is intentionally a heuristic. The application should not require the
		model to always speak JSON, but when it does, we want to preserve the parsed
		shape instead of forcing every caller to decode it again.
		"""

		candidate = self._strip_code_fences(content).strip()
		if not candidate:
			return None
		if not candidate.startswith(("{", "[")):
			return None
		try:
			parsed = json.loads(candidate)
		except json.JSONDecodeError:
			return None
		return parsed if isinstance(parsed, dict) else {"items": parsed}

	def _strip_code_fences(self, content: str) -> str:
		"""Remove a single JSON code fence if the model wrapped the payload."""

		fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", content, flags=re.DOTALL | re.IGNORECASE)
		if fence_match:
			return fence_match.group(1)
		return content

	def _extract_usage(self, raw_response: Mapping[str, Any]) -> AIUsageStats | None:
		"""Map provider-specific counts into a stable usage model when possible."""

		prompt_eval_count = raw_response.get("prompt_eval_count")
		eval_count = raw_response.get("eval_count")
		if prompt_eval_count is None and eval_count is None:
			return None

		prompt_tokens = int(prompt_eval_count) if prompt_eval_count is not None else None
		completion_tokens = int(eval_count) if eval_count is not None else None
		total_tokens = None
		if prompt_tokens is not None or completion_tokens is not None:
			total_tokens = (prompt_tokens or 0) + (completion_tokens or 0)

		return AIUsageStats(
			prompt_tokens=prompt_tokens,
			completion_tokens=completion_tokens,
			total_tokens=total_tokens,
		)

	def _extract_metadata(self, raw_response: Mapping[str, Any]) -> dict[str, Any]:
		"""Preserve non-core provider fields for diagnostics and later observability."""

		metadata = dict(raw_response)
		metadata.pop("message", None)
		metadata.pop("response", None)
		return metadata

	def _extract_stream_metadata(self, raw_chunk: Mapping[str, Any]) -> dict[str, Any]:
		metadata = dict(raw_chunk)
		metadata.pop("delta", None)
		metadata.pop("accumulated_text", None)
		metadata.pop("done", None)
		metadata.pop("finish_reason", None)
		metadata.pop("done_reason", None)
		return metadata
