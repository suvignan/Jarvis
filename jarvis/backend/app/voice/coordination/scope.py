"""Lightweight pipeline orchestration helper.

PipelineScope owns a set of resources (producers/processors/consumers or
generic objects) and uses a `TaskCoordinator` to ensure deterministic
flush -> cancel -> aclose ordering during shutdown.

The helper is intentionally small and explicit so callers can reason about
resource ownership without a heavyweight orchestration framework.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Awaitable, Callable

from app.core.logger import get_logger
from app.voice.coordination.primitives import CancellationTokenSource, TaskCoordinator
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


@dataclass
class _ResourceEntry:
    obj: Any
    name: str


class PipelineScope:
    """Register resources and coordinate deterministic shutdown.

    Usage:
        scope = PipelineScope()
        scope.register(processor, "asr")
        async with scope:
            # run tasks registered with scope.create_task(...)
            ...
    """

    def __init__(self, *, coordinator: TaskCoordinator | None = None, observability: VoiceObservabilitySink | None = None, name: str = "pipeline") -> None:
        self._coordinator = coordinator or TaskCoordinator()
        self._resources: list[_ResourceEntry] = []
        self._logger = get_logger(self.__class__.__name__)
        self._observability = observability or NoopVoiceObservability()
        self._name = name

    @property
    def token(self):
        return self._coordinator.token

    def register(self, obj: Any, *, name: str | None = None) -> None:
        self._resources.append(_ResourceEntry(obj=obj, name=name or getattr(obj, "__class__", type(obj)).__name__))

    def create_task(self, coro: Awaitable[Any], *, name: str | None = None) -> asyncio.Task[Any]:
        return self._coordinator.create_task(coro, name=name)

    async def _call_optional(self, method_name: str, *, timeout: float | None = None) -> None:
        """Call method_name on all registered resources that implement it, concurrently."""
        tasks = []
        for r in self._resources:
            method = getattr(r.obj, method_name, None)
            if method is None:
                continue
            async def _call(meth: Callable[..., Awaitable[Any]], resource_name: str):
                try:
                    await meth()
                except Exception as exc:
                    self._logger.exception("Resource %s.%s failed", resource_name, method_name, extra={"exception": repr(exc)})
            tasks.append(asyncio.create_task(_call(method, r.name)))

        if not tasks:
            return

        group = asyncio.gather(*tasks, return_exceptions=True)
        try:
            if timeout is None:
                await group
            else:
                await asyncio.wait_for(group, timeout=timeout)
        except asyncio.TimeoutError:
            self._logger.warning("Timeout calling %s on resources", method_name, extra={"timeout": timeout})

    async def shutdown(self, *, reason: str | None = None, timeout_seconds: float | None = None) -> None:
        """Perform ordered shutdown:
        1. flush (if supported)
        2. request cancellation
        3. stop accepting new work
        4. aclose resources
        5. await remaining tasks
        """

        start = _utc_now()
        self._logger.info("Pipeline shutdown started", extra={"reason": reason})

        # 1) flush
        await self._call_optional("flush", timeout=timeout_seconds)

        # 2) request cancellation
        self._coordinator.cancel_all(reason)

        # 3) best-effort stop accepting new work: call close if available
        await self._call_optional("close", timeout=timeout_seconds)

        # 4) aclose resources
        await self._call_optional("aclose", timeout=timeout_seconds)

        # 5) await tracked tasks
        await self._coordinator.wait_closed(timeout_seconds=timeout_seconds)

        duration = (datetime.now(tz=UTC) - start).total_seconds()
        try:
            self._observability.record_pipeline_timing(self._name, None, duration)
        except Exception:
            pass

        self._logger.info("Pipeline shutdown completed", extra={"duration_seconds": duration})

    async def __aenter__(self) -> "PipelineScope":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.shutdown(reason=str(exc) if exc else None)
