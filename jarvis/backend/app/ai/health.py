"""AI health probe helpers for startup validation.

This module exists to keep health-check logic out of the provider and
orchestrator. The provider should keep talking to Ollama, while this module
decides how to verify reachability, model availability, warmup, and a tiny
inference sanity check during startup.

That separation matters because health checks are control-plane behavior, not
request-time inference behavior. If health logic leaks into the provider, the
production path becomes harder to reason about and harder to test.
"""

from __future__ import annotations

import json
import time
from enum import StrEnum
from datetime import UTC, datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import anyio
from pydantic import BaseModel, ConfigDict, Field

from app.ai.config import AISettings
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.schemas.ai_response import AIChatMessage, AIMessageRole, AIRequestContext
from app.core.exceptions import ExternalServiceError
from app.core.logger import get_logger


class AIHealthStatus(StrEnum):
	"""Simple string status values for AI health probes."""

	HEALTHY = "healthy"
	DEGRADED = "degraded"
	UNHEALTHY = "unhealthy"


class AIHealthReport(BaseModel):
	"""Structured result from an AI startup probe."""

	model_config = ConfigDict(extra="ignore")

	provider_name: str = "ollama"
	model_name: str = ""
	status: str = AIHealthStatus.UNHEALTHY
	provider_reachable: bool = False
	model_available: bool = False
	warmup_successful: bool = False
	sanity_check_successful: bool = False
	latency_ms: float | None = None
	checked_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
	message: str = ""
	details: dict[str, Any] = Field(default_factory=dict)


class AIHealthProbe:
	"""Run lightweight startup checks against the configured Ollama provider."""

	def __init__(self, settings: AISettings, provider: OllamaProvider, logger=None) -> None:
		self._settings = settings
		self._provider = provider
		self._logger = logger or get_logger(self.__class__.__name__)

	async def probe(self) -> AIHealthReport:
		"""Check provider reachability, model presence, warmup, and sanity output."""

		started_at = time.perf_counter()
		report = AIHealthReport(provider_name=self._settings.provider_name, model_name=self._settings.model_name)
		details: dict[str, Any] = {}

		try:
			if self._settings.health.check_provider:
				provider_payload = await self._check_provider()
				report.provider_reachable = True
				details["provider"] = provider_payload

			if self._settings.health.check_model_availability:
				report.model_available = self._check_model_availability(details)

			if report.provider_reachable and report.model_available and self._settings.health.perform_warmup:
				warmup_text = await self._run_warmup()
				report.warmup_successful = bool(warmup_text.strip())
				details["warmup_text"] = warmup_text[:200]

			if report.provider_reachable and report.model_available and self._settings.health.perform_sanity_inference:
				sanity_ok, sanity_text = await self._run_sanity_inference()
				report.sanity_check_successful = sanity_ok
				details["sanity_text"] = sanity_text[:200]

			if report.provider_reachable and report.model_available and (report.warmup_successful or not self._settings.health.perform_warmup) and (report.sanity_check_successful or not self._settings.health.perform_sanity_inference):
				report.status = AIHealthStatus.HEALTHY
				report.message = "AI provider and model verified"
			elif report.provider_reachable or report.model_available:
				report.status = AIHealthStatus.DEGRADED
				report.message = "AI provider partially available"
			else:
				report.status = AIHealthStatus.UNHEALTHY
				report.message = "AI provider unavailable"
		except Exception as exc:  # noqa: BLE001 - health checks should report the failure rather than hide it
			report.status = AIHealthStatus.UNHEALTHY
			report.message = str(exc)
			details["exception_type"] = exc.__class__.__name__
			details["exception"] = str(exc)

		report.latency_ms = (time.perf_counter() - started_at) * 1000
		report.details = details
		self._logger.info(
			"AI health probe completed",
			extra={
				"provider_name": report.provider_name,
				"model_name": report.model_name,
				"status": report.status,
				"provider_reachable": report.provider_reachable,
				"model_available": report.model_available,
				"warmup_successful": report.warmup_successful,
				"sanity_check_successful": report.sanity_check_successful,
				"latency_ms": round(report.latency_ms, 2) if report.latency_ms is not None else None,
			},
		)
		return report

	async def _check_provider(self) -> dict[str, Any]:
		return await anyio.to_thread.run_sync(self._check_provider_sync)

	def _check_provider_sync(self) -> dict[str, Any]:
		request = Request(
			url=f"{self._settings.base_url.rstrip('/')}/api/tags",
			headers={"Accept": "application/json"},
			method="GET",
		)
		started_at = time.perf_counter()
		try:
			with urlopen(request, timeout=self._settings.timeouts.health_probe_seconds) as response:
				payload = json.loads(response.read().decode("utf-8", errors="replace"))
				return {
					"latency_ms": round((time.perf_counter() - started_at) * 1000, 2),
					"payload": payload,
				}
		except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
			raise ExternalServiceError(f"Ollama provider health check failed: {exc}") from exc

	def _check_model_availability(self, details: dict[str, Any]) -> bool:
		provider_payload = details.get("provider", {})
		available_models = provider_payload.get("payload", {}).get("models", []) if isinstance(provider_payload, dict) else []
		for model_item in available_models:
			if isinstance(model_item, dict) and model_item.get("name") == self._settings.model_name:
				return True
		return False

	async def _run_warmup(self) -> str:
		response = await self._provider.generate(
			[AIChatMessage(role=AIMessageRole.USER, content=self._settings.health.warmup_prompt)],
			request_context=AIRequestContext(
				request_id=f"health-{int(time.time() * 1000)}",
				provider=self._settings.provider_name,
				model=self._settings.model_name,
				metadata={"health_probe": True, "probe_kind": "warmup"},
			),
		)
		message = response.get("message") or {}
		if isinstance(message, dict):
			return str(message.get("content", ""))
		return str(response.get("response", ""))

	async def _run_sanity_inference(self) -> tuple[bool, str]:
		response = await self._provider.generate(
			[AIChatMessage(role=AIMessageRole.USER, content="Reply with pong in one word." )],
			request_context=AIRequestContext(
				request_id=f"health-{int(time.time() * 1000)}-sanity",
				provider=self._settings.provider_name,
				model=self._settings.model_name,
				metadata={"health_probe": True, "probe_kind": "sanity"},
			),
		)
		message = response.get("message") or {}
		text = ""
		if isinstance(message, dict):
			text = str(message.get("content", "")).strip()
		else:
			text = str(response.get("response", "")).strip()
		return (bool(text), text)
