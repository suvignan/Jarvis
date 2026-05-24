"""Ollama client used only for model communication.

This service deliberately does not know anything about microphone input,
transcription, or speech playback. That separation keeps the Ollama boundary
small and makes it easier to swap models later without touching the pipeline.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Iterator, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import AppSettings
from app.core.exceptions import ExternalServiceError
from app.core.logger import get_logger


@dataclass(slots=True)
class ChatMessage:
	role: str
	content: str


class OllamaLLMService:
	"""Talks to the local Ollama server over HTTP.

	The methods here are synchronous on purpose. They do blocking network I/O,
	but they do not need to manage orchestration state. The caller decides when
	to run them in a worker thread.
	"""

	def __init__(self, settings: AppSettings, logger=None) -> None:
		self._settings = settings
		self._logger = logger or get_logger(self.__class__.__name__)

	def generate_response(
		self,
		user_text: str,
		*,
		system_prompt: str | None = None,
		history: Sequence[ChatMessage] | None = None,
	) -> str:
		messages = self._build_messages(user_text, system_prompt=system_prompt, history=history)
		response = self._post_chat(messages)
		return self._extract_message_text(response)

	def stream_response(
		self,
		user_text: str,
		*,
		system_prompt: str | None = None,
		history: Sequence[ChatMessage] | None = None,
	) -> Iterator[str]:
		messages = self._build_messages(user_text, system_prompt=system_prompt, history=history)
		yield from self._stream_chat(messages)

	def _build_messages(
		self,
		user_text: str,
		*,
		system_prompt: str | None,
		history: Sequence[ChatMessage] | None,
	) -> list[dict[str, str]]:
		# Ollama expects a chat-shaped message list, so this method keeps the
		# provider-specific payload assembly in one place.
		messages: list[dict[str, str]] = []
		if system_prompt:
			messages.append({"role": "system", "content": system_prompt})
		elif self._settings.ollama_system_prompt:
			messages.append({"role": "system", "content": self._settings.ollama_system_prompt})

		if history:
			for message in history:
				messages.append({"role": message.role, "content": message.content})

		messages.append({"role": "user", "content": user_text})
		return messages

	def _post_chat(self, messages: list[dict[str, str]]) -> dict:
		payload = {
			"model": self._settings.ollama_model,
			"messages": messages,
			"stream": False,
		}
		return self._request_with_retries("/api/chat", payload)

	def _stream_chat(self, messages: list[dict[str, str]]) -> Iterator[str]:
		payload = {
			"model": self._settings.ollama_model,
			"messages": messages,
			"stream": True,
		}
		request = self._build_request("/api/chat", payload)

		try:
			with urlopen(request, timeout=self._settings.ollama_timeout_seconds) as response:
				for raw_line in response:
					line = raw_line.decode("utf-8", errors="replace").strip()
					if not line:
						continue
					chunk = json.loads(line)
					if error_message := chunk.get("error"):
						raise ExternalServiceError(f"Ollama stream error: {error_message}")
					content = chunk.get("message", {}).get("content", "")
					if content:
						yield content
					if chunk.get("done"):
						break
		except (HTTPError, URLError, TimeoutError) as exc:
			raise ExternalServiceError(f"Ollama stream failed: {exc}") from exc

	def _request_with_retries(self, path: str, payload: dict) -> dict:
		# Retries belong here because this is the lowest layer that knows about
		# HTTP failures. The orchestration layer should not care about backoff math.
		attempts = max(1, self._settings.ollama_max_retries + 1)
		backoff_seconds = 0.5
		last_error: Exception | None = None

		for attempt in range(attempts):
			try:
				request = self._build_request(path, payload)
				with urlopen(request, timeout=self._settings.ollama_timeout_seconds) as response:
					raw_response = response.read().decode("utf-8", errors="replace")
				return json.loads(raw_response)
			except HTTPError as exc:
				last_error = exc
				body = exc.read().decode("utf-8", errors="replace")
				if (exc.code >= 500 or exc.code == 429) and attempt < attempts - 1:
					time.sleep(backoff_seconds)
					backoff_seconds *= 2
					continue
				raise ExternalServiceError(
					f"Ollama request failed with HTTP {exc.code}: {body or exc.reason}"
				) from exc
			except (URLError, TimeoutError, json.JSONDecodeError) as exc:
				last_error = exc
				if attempt < attempts - 1:
					time.sleep(backoff_seconds)
					backoff_seconds *= 2
					continue
				raise ExternalServiceError(f"Ollama request failed: {exc}") from exc

		raise ExternalServiceError(f"Ollama request failed after retries: {last_error}")

	def _build_request(self, path: str, payload: dict) -> Request:
		url = f"{self._settings.ollama_base_url.rstrip('/')}{path}"
		encoded_payload = json.dumps(payload).encode("utf-8")
		return Request(
			url=url,
			data=encoded_payload,
			headers={"Content-Type": "application/json"},
			method="POST",
		)

	def _extract_message_text(self, payload: dict) -> str:
		# Ollama responses vary a bit by endpoint and model version, so we accept
		# the common shapes instead of coupling the rest of the app to one format.
		message = payload.get("message") or {}
		content = message.get("content", "")
		if content:
			return content.strip()
		if payload.get("response"):
			return str(payload["response"]).strip()
		raise ExternalServiceError("Ollama returned an empty message payload")
