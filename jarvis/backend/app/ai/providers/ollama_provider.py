"""Provider-specific Ollama transport for the AI orchestration layer.

This file stays deliberately low-level. It knows how to talk to Ollama's HTTP
API, how to retry transient failures, and how to surface raw payloads or raw
stream chunks. It does not decide how prompts are built, how responses are
parsed, or how conversation state is stored.

That separation is what keeps the rest of the AI stack maintainable: the
orchestrator can swap providers later without having to understand HTTP wire
details, and the provider can evolve without changing prompt logic.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import anyio

from app.ai.config import AISettings
from app.ai.schemas.ai_response import AIChatMessage, AIRequestContext
from app.core.exceptions import ExternalServiceError
from app.core.logger import get_logger


class OllamaProvider:
	"""Thin async wrapper around the Ollama chat API.

	The public methods are async because the orchestration layer should be able
	to await provider work without blocking FastAPI's event loop. Internally, the
	HTTP call is still synchronous because the standard library client is enough
	for a local-first deployment and keeps dependencies small.
	"""

	provider_name = "ollama"

	def __init__(self, settings: AISettings, logger=None) -> None:
		self._settings = settings
		self._logger = logger or get_logger(self.__class__.__name__)

	@property
	def default_model(self) -> str:
		"""Expose the configured default model for callers that need a fallback."""

		return self._settings.model_name

	async def generate(
		self,
		messages: Sequence[AIChatMessage],
		*,
		request_context: AIRequestContext | None = None,
	) -> dict[str, Any]:
		"""Return one complete Ollama chat response as a raw payload.

		The provider does not normalize the response yet. That responsibility
		belongs to the parser layer, which can then evolve independently from the
		transport details.
		"""

		payload = self._build_payload(messages, stream=False, request_context=request_context)
		started_at = time.perf_counter()
		try:
			raw_response = await anyio.to_thread.run_sync(self._request_with_retries, "/api/chat", payload)
		except ExternalServiceError:
			raise
		except Exception as exc:  # noqa: BLE001 - normalize unexpected transport failures
			raise ExternalServiceError(f"Ollama request failed: {exc}") from exc

		self._log_completion("generate", request_context, started_at)
		return raw_response

	async def stream(
		self,
		messages: Sequence[AIChatMessage],
		*,
		request_context: AIRequestContext | None = None,
	) -> AsyncIterator[dict[str, Any]]:
		"""Yield raw Ollama stream chunks without interpreting them.

		A small task group bridges the blocking HTTP reader into async code. The
		worker thread pushes chunks into an AnyIO memory stream, and the async
		caller consumes them one by one. This keeps streaming cancellation-safe
		without introducing a heavier async HTTP dependency.
		"""

		payload = self._build_payload(messages, stream=True, request_context=request_context)
		send_stream, receive_stream = anyio.create_memory_object_stream[dict[str, Any]](
			self._settings.streaming.chunk_buffer_size
		)

		async with send_stream, receive_stream:
			async with anyio.create_task_group() as task_group:
				task_group.start_soon(self._stream_worker, send_stream, payload, request_context)
				try:
					async for chunk in receive_stream:
						if error_message := chunk.get("error"):
							raise ExternalServiceError(f"Ollama stream error: {error_message}")
						yield chunk
				finally:
					# Cancelling the task group on early exit prevents the worker thread
					# from continuing to push chunks after the consumer has stopped.
					task_group.cancel_scope.cancel()

	def _build_payload(
		self,
		messages: Sequence[AIChatMessage],
		*,
		stream: bool,
		request_context: AIRequestContext | None,
	) -> dict[str, Any]:
		"""Translate typed messages into Ollama's expected JSON payload."""

		# Prompt assembly is intentionally not done here. The provider only maps a
		# typed message list into the exact JSON shape that Ollama expects.
		payload_messages = [{"role": message.role.value, "content": message.content} for message in messages]
		payload: dict[str, Any] = {
			"model": request_context.model if request_context and request_context.model else self._settings.model_name,
			"messages": payload_messages,
			"stream": stream,
		}
		if request_context and request_context.metadata:
			payload["options"] = request_context.metadata.get("options", {})
		return payload

	async def _stream_worker(
		self,
		send_stream: anyio.abc.ObjectSendStream[dict[str, Any]],
		payload: dict[str, Any],
		request_context: AIRequestContext | None,
	) -> None:
		await anyio.to_thread.run_sync(
			self._stream_chat_sync,
			send_stream,
			payload,
			request_context,
			abandon_on_cancel=True,
		)

	def _stream_chat_sync(
		self,
		send_stream: anyio.abc.ObjectSendStream[dict[str, Any]],
		payload: dict[str, Any],
		request_context: AIRequestContext | None,
	) -> None:
		request = self._build_request("/api/chat", payload)
		accumulated_text = ""
		chunk_index = 0

		try:
			with urlopen(request, timeout=self._settings.request_timeout_seconds) as response:
				for raw_line in response:
					line = raw_line.decode("utf-8", errors="replace").strip()
					if not line:
						continue

					chunk = json.loads(line)
					if error_message := chunk.get("error"):
						raise ExternalServiceError(f"Ollama stream error: {error_message}")

					message = chunk.get("message") or {}
					delta = str(message.get("content", ""))
					if delta:
						accumulated_text += delta

					chunk_payload = {
						"request_id": request_context.request_id if request_context else None,
						"provider": self.provider_name,
						"model": payload.get("model"),
						"chunk_index": chunk_index,
						"delta": delta,
						"accumulated_text": accumulated_text,
						"done": bool(chunk.get("done")),
						"finish_reason": chunk.get("done_reason") or message.get("done_reason"),
						"created_at": time.time(),
						"metadata": {"raw": chunk},
					}
					anyio.from_thread.run(send_stream.send, chunk_payload)
					chunk_index += 1
					if chunk.get("done"):
						break
		except Exception as exc:  # noqa: BLE001 - convert transport failures into one domain error
			self._logger.exception(
				"Ollama stream failed",
				extra={"request_id": request_context.request_id if request_context else None},
			)
			try:
				anyio.from_thread.run(
					send_stream.send,
					{
						"request_id": request_context.request_id if request_context else None,
						"provider": self.provider_name,
						"model": payload.get("model"),
						"chunk_index": chunk_index,
						"delta": "",
						"accumulated_text": accumulated_text,
						"done": True,
						"finish_reason": "error",
						"created_at": time.time(),
						"error": str(exc),
						"metadata": {"exception_type": exc.__class__.__name__},
					},
				)
			except Exception:  # noqa: BLE001 - best effort; the receive side may already be closed
				pass
		finally:
			try:
				anyio.from_thread.run(send_stream.aclose)
			except Exception:  # noqa: BLE001 - best effort cleanup
				pass

	def _request_with_retries(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
		"""Run one blocking Ollama request with simple exponential backoff."""

		attempts = max(1, self._settings.max_retries + 1)
		backoff_seconds = self._settings.retries.initial_backoff_seconds
		last_error: Exception | None = None

		for attempt in range(attempts):
			try:
				request = self._build_request(path, payload)
				with urlopen(request, timeout=self._settings.request_timeout_seconds) as response:
					raw_response = response.read().decode("utf-8", errors="replace")
				return json.loads(raw_response)
			except HTTPError as exc:
				last_error = exc
				body = exc.read().decode("utf-8", errors="replace")
				if (exc.code >= 500 or exc.code == 429) and attempt < attempts - 1:
					time.sleep(backoff_seconds)
					backoff_seconds = min(backoff_seconds * 2, self._settings.retries.max_backoff_seconds)
					continue
				raise ExternalServiceError(
					f"Ollama request failed with HTTP {exc.code}: {body or exc.reason}"
				) from exc
			except (URLError, TimeoutError, json.JSONDecodeError) as exc:
				last_error = exc
				if attempt < attempts - 1:
					time.sleep(backoff_seconds)
					backoff_seconds = min(backoff_seconds * 2, self._settings.retries.max_backoff_seconds)
					continue
				raise ExternalServiceError(f"Ollama request failed: {exc}") from exc

		raise ExternalServiceError(f"Ollama request failed after retries: {last_error}")

	def _build_request(self, path: str, payload: dict[str, Any]) -> Request:
		url = f"{self._settings.base_url.rstrip('/')}{path}"
		encoded_payload = json.dumps(payload).encode("utf-8")
		return Request(
			url=url,
			data=encoded_payload,
			headers={"Content-Type": "application/json"},
			method="POST",
		)

	def _log_completion(
		self,
		action: str,
		request_context: AIRequestContext | None,
		started_at: float,
	) -> None:
		elapsed_ms = (time.perf_counter() - started_at) * 1000
		self._logger.info(
			"Ollama request completed",
			extra={
				"action": action,
				"request_id": request_context.request_id if request_context else None,
				"model": request_context.model if request_context else self._settings.model_name,
				"duration_ms": round(elapsed_ms, 2),
			},
		)
