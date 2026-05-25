"""Cancellation-safe coordination helpers.

The realtime pipeline will have several long-lived tasks running at once.
This module keeps their lifecycle management small and explicit: one shared
token for cancellation propagation and one coordinator that owns task cleanup.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Awaitable

from app.core.logger import get_logger
from app.voice.pipeline.state import PipelineShutdownReason
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink


_DEFAULT_SHUTDOWN_TIMEOUT = 5.0


def _utc_now() -> datetime:
	return datetime.now(tz=UTC)


class PipelineCancelledError(asyncio.CancelledError):
	"""Raised when code checks the shared token after cancellation."""


@dataclass(slots=True)
class CancellationToken:
	"""A read-only view of pipeline cancellation state."""

	_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
	reason: str | None = None
	cancelled_at: datetime | None = None

	@property
	def is_cancelled(self) -> bool:
		return self._event.is_set()

	async def wait(self) -> None:
		await self._event.wait()

	def raise_if_cancelled(self) -> None:
		if self.is_cancelled:
			raise PipelineCancelledError(self.reason or "pipeline cancelled")

	def _cancel(self, reason: str | None = None) -> None:
		if self._event.is_set():
			return
		self.reason = reason
		self.cancelled_at = _utc_now()
		self._event.set()


class CancellationTokenSource:
	"""Owns the write side of a shared cancellation token."""

	def __init__(self) -> None:
		self._token = CancellationToken()

	@property
	def token(self) -> CancellationToken:
		return self._token

	def cancel(self, reason: str | None = None) -> None:
		self._token._cancel(reason)


class TaskCoordinator:
	"""Track tasks and cancel them deterministically during shutdown."""

	def __init__(self, *, token_source: CancellationTokenSource | None = None) -> None:
		self._token_source = token_source or CancellationTokenSource()
		self._tasks: set[asyncio.Task[Any]] = set()
		self._exceptions: list[BaseException] = []
		self._closed = False
		self._logger = get_logger(self.__class__.__name__)
		self._shutdown_timeout_seconds = _DEFAULT_SHUTDOWN_TIMEOUT
		# optional observability sink
		self._observability: VoiceObservabilitySink | None = None

	def set_observability(self, sink: VoiceObservabilitySink | None) -> None:
		self._observability = sink or NoopVoiceObservability()

	@property
	def token(self) -> CancellationToken:
		return self._token_source.token

	@property
	def is_closed(self) -> bool:
		return self._closed

	def create_task(self, coro: Awaitable[Any], *, name: str | None = None) -> asyncio.Task[Any]:
		"""Register a task so shutdown can await it later."""

		if self._closed:
			raise RuntimeError("task coordinator is closed")
		task = asyncio.create_task(coro, name=name)
		self._tasks.add(task)

		def _on_done(t: asyncio.Task[Any]) -> None:
			# Remove from tracking and capture exceptions for later inspection
			try:
				self._tasks.discard(t)
				exc = t.exception()
				if exc is not None:
					# Keep exceptions visible so shutdown can report them
					self._exceptions.append(exc)
					self._logger.exception("Task failed", extra={"task_name": name, "exception": repr(exc)})
					# observability: count or record failure
					try:
						if self._observability:
							self._observability.record_latency("task.failure", 0.0, pipeline_id=None, trace_id=None, stage_name=name)
					except Exception:
						pass
			except asyncio.CancelledError:
				# Cancellation is expected during shutdown
				pass

		task.add_done_callback(_on_done)
		return task

	def cancel_all(self, reason: str | None = None) -> None:
		"""Request cancellation for the shared token and every tracked task."""

		self._token_source.cancel(reason)
		for task in tuple(self._tasks):
			try:
				task.cancel()
			except Exception:
				self._logger.exception("Failed to cancel task", extra={"task": repr(task)})

	async def wait_closed(self, *, timeout_seconds: float | None = None) -> None:
		"""Wait for tracked tasks to finish and mark the coordinator closed."""

		if self._tasks:
			group = asyncio.gather(*self._tasks, return_exceptions=True)
			try:
				if timeout_seconds is None:
					await group
				else:
					await asyncio.wait_for(group, timeout=timeout_seconds)
			except asyncio.TimeoutError:
				self._logger.warning("Timeout waiting for tasks to finish during shutdown", extra={"timeout_seconds": timeout_seconds})
			except Exception:
				self._logger.exception("Unexpected error while waiting for tasks")

		# Log any captured exceptions so they are visible post-shutdown
		if self._exceptions:
			for exc in self._exceptions:
				self._logger.error("Task captured exception during lifecycle: %s", repr(exc))

		self._closed = True

	async def shutdown(self, *, reason: str | None = None, timeout_seconds: float | None = None) -> None:
		"""Cancel everything and wait for deterministic cleanup."""

		self._logger.info("Shutdown requested", extra={"reason": reason})
		self.cancel_all(reason)
		await self.wait_closed(timeout_seconds=(timeout_seconds if timeout_seconds is not None else self._shutdown_timeout_seconds))

	async def __aenter__(self) -> "TaskCoordinator":
		return self

	async def __aexit__(self, exc_type, exc, tb) -> None:
		await self.shutdown(reason=str(exc) if exc else PipelineShutdownReason.SHUTDOWN.value)
