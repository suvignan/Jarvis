"""Bridge that propagates InterruptionController signals to the output coordinator."""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import Optional

from app.voice.synthesis.interruption_controller import InterruptionController
from app.voice.coordination.primitives import TaskCoordinator

logger = logging.getLogger("interruption_bridge")


class InterruptionBridge:
    def __init__(self, interruption_controller: InterruptionController, output_coordinator) -> None:
        self._interrupt = interruption_controller
        self._coordinator = output_coordinator
        self._task: Optional[asyncio.Task] = None

    async def start(self, task_coordinator: TaskCoordinator | None = None) -> None:
        if task_coordinator:
            self._task = task_coordinator.create_task(self._watch_loop(), name="interruption-bridge")
        else:
            self._task = asyncio.create_task(self._watch_loop(), name="interruption-bridge")

    async def _watch_loop(self) -> None:
        # Wait for the shared cancellation token and then trigger coordinator interrupt
        token = self._interrupt.cancellation_token
        try:
            await token.wait()
        except Exception:
            logger.exception("Error while waiting for interruption token")

        try:
            await self._coordinator.interrupt()
        except Exception:
            logger.exception("Error while propagating interruption to coordinator")

    async def aclose(self) -> None:
        """Cancel the watcher task and let the coordinator shut down separately."""
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self._task
