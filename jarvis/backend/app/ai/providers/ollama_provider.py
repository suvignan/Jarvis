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
import asyncio
import threading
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
		"""Yield one deterministic chunk derived from the non-streaming response.

		The previous streaming bridge could trip AnyIO cancel-scope cleanup during
		voice-turn shutdown on Windows. For stabilization we keep the async API but
		normalize the provider into a single final chunk, which still preserves the
		orchestration contract and removes the cleanup race.
		"""

		# Production-grade streaming bridge:
		# - run the blocking HTTP reader in a background thread
		# - push chunks into an asyncio.Queue via loop.call_soon_threadsafe
		# - consume the queue in this async generator, handling cancellations
		started_at = time.perf_counter()
		payload = self._build_payload(messages, stream=True, request_context=request_context)

		queue: "asyncio.Queue[dict[str, Any] | None]" = asyncio.Queue()
		stop_event = threading.Event()
		loop = asyncio.get_running_loop()

		def send_callback(chunk: dict[str, Any] | None) -> None:
			try:
				loop.call_soon_threadsafe(queue.put_nowait, chunk)
			except Exception:
				# If the loop is already shutting down, there's nothing we can do.
				pass

		thread = threading.Thread(
			target=self._stream_chat_thread,
			args=(send_callback, payload, request_context, stop_event),
			daemon=True,
		)

		self._logger.info("[STREAM] started", extra={"request_id": request_context.request_id if request_context else None})
		thread.start()

		chunk_index = 0
		accumulated_text = ""
		try:
			while True:
				chunk = await queue.get()
				if chunk is None:
					break
				# Observability
				self._logger.info("[STREAM] chunk received", extra={"request_id": request_context.request_id if request_context else None, "chunk_index": chunk.get("chunk_index")})
				chunk_index = chunk.get("chunk_index", chunk_index)
				accumulated_text = chunk.get("accumulated_text", accumulated_text)
				yield chunk
		except (GeneratorExit, asyncio.CancelledError):
			# Consumer cancelled (client disconnected / request aborted).
			self._logger.warning("[STREAM] cancelled", extra={"request_id": request_context.request_id if request_context else None})
			stop_event.set()
			raise
		except Exception as exc:  # pragma: no cover - defensive
			self._logger.exception("[STREAM] error", extra={"request_id": request_context.request_id if request_context else None})
			raise
		finally:
			# Ensure background thread is signalled to stop and we wait briefly for cleanup.
			self._logger.info("[STREAM] cleanup begin", extra={"request_id": request_context.request_id if request_context else None})
			stop_event.set()
			try:
				thread.join(timeout=2.0)
			except Exception:
				pass
			self._logger.info("[STREAM] cleanup complete", extra={"request_id": request_context.request_id if request_context else None})
			self._log_completion("stream", request_context, started_at)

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

		# Keep the original thread-based implementation for direct callers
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

	def _stream_chat_thread(
		self,
		send_callback,
		payload: dict[str, Any],
		request_context: AIRequestContext | None,
		stop_event: threading.Event,
	) -> None:
		"""Blocking thread worker that reads Ollama stream and calls `send_callback`.
		The callback is executed via `loop.call_soon_threadsafe` from the caller.
		"""
		request = self._build_request("/api/chat", payload)
		accumulated_text = ""
		chunk_index = 0
		try:
			with urlopen(request, timeout=self._settings.request_timeout_seconds) as response:
				for raw_line in response:
					if stop_event.is_set():
						break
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
					try:
						send_callback(chunk_payload)
					except Exception:
						# best-effort; consumer may have gone away
						pass
					chunk_index += 1
					if chunk.get("done"):
						break
		except Exception as exc:  # noqa: BLE001
			self._logger.exception(
				"Ollama stream failed (thread)",
				extra={"request_id": request_context.request_id if request_context else None},
			)
			try:
				send_callback(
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
			except Exception:
				pass
		finally:
			# Signal EOF to the consumer
			try:
				send_callback(None)
			except Exception:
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
