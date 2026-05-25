"""Play queued audio to a managed device with interruption-safety.

This coordinator is the deterministic bridge between the bounded
`PlaybackQueue` and a single `AudioOutputProvider` instance managed by
`DeviceManager`.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import Optional

from app.voice.synthesis.playback_queue import PlaybackQueue
from app.voice.coordination.primitives import CancellationToken, TaskCoordinator
from app.voice.synthesis.interruption_controller import InterruptionController
from .device_manager import DeviceManager
from .pcm_player import PCMPlayer
from .playback_metrics import PlaybackMetrics

logger = logging.getLogger("output_coordinator")


class OutputCoordinator:
    def __init__(
        self,
        device_manager: DeviceManager,
        playback_queue: PlaybackQueue,
        interruption_controller: InterruptionController,
        *,
        task_coordinator: TaskCoordinator | None = None,
        metrics: PlaybackMetrics | None = None,
    ) -> None:
        self._device_manager = device_manager
        self._queue = playback_queue
        self._interrupt = interruption_controller
        self._task_coordinator = task_coordinator
        self._metrics = metrics or PlaybackMetrics()
        self._running_task: Optional[asyncio.Task] = None
        self._stop_lock = asyncio.Lock()

    async def start(self) -> None:
        if self._task_coordinator:
            self._running_task = self._task_coordinator.create_task(self._run_loop(), name="output-coordinator")
        else:
            self._running_task = asyncio.create_task(self._run_loop(), name="output-coordinator")

    async def _run_loop(self) -> None:
        """Main loop: dequeue playback items and play them sequentially."""
        while True:
            # Stop if pipeline cancelled
            token = None
            if self._task_coordinator:
                token = self._task_coordinator.token
                if token.is_cancelled:
                    break

            try:
                metadata = await self._queue.dequeue(cancellation_token=(token if token is not None else None))
            except Exception as exc:
                # queue closed or cancelled -> exit loop
                logger.debug("playback queue closed or cancelled: %s", exc)
                break

            # Acquire provider and play
            provider = await self._device_manager.acquire()
            player = PCMPlayer(provider, metrics=self._metrics)

            async def single_chunk_iter():
                # yield the chunk's bytes only
                yield metadata.audio_chunk.audio_bytes

            try:
                # record startup latency
                latency = 0.0
                if metadata.queued_at:
                    latency = asyncio.get_event_loop().time() - metadata.queued_at
                self._metrics.record_startup_latency("playback.startup", latency)

                await player.play_chunks(single_chunk_iter(), token=(self._task_coordinator.token if self._task_coordinator else None))

                # record completion
                metadata.playback_completed_at = asyncio.get_event_loop().time()

            except Exception:
                logger.exception("Error during playback; attempting device restart and cleanup")
                try:
                    await self._device_manager.restart()
                except Exception:
                    logger.exception("Device restart failed")

            # If an interruption was signalled, ensure playback is stopped and drained
            if self._interrupt.is_interrupted:
                try:
                    dropped = len(await self._queue.drain())
                    self._interrupt.record_playback_cancelled(items_dropped=dropped)
                    self._metrics.record_interruption("playback", 0.0, reason=self._interrupt.state.reason)
                except Exception:
                    logger.exception("Error while draining queue during interruption")

        # exit loop cleanup
        try:
            await self._device_manager.close()
        except Exception:
            logger.exception("Error closing device during coordinator shutdown")

    async def interrupt(self) -> None:
        """Immediate stop of active playback and drain of queued items."""
        async with self._stop_lock:
            try:
                provider = await self._device_manager.acquire()
                await provider.stop()
            except Exception:
                logger.exception("Error stopping provider during interrupt")
            try:
                dropped = len(await self._queue.drain())
                self._interrupt.record_playback_cancelled(items_dropped=dropped)
            except Exception:
                logger.exception("Error draining queue during interrupt")

    async def aclose(self) -> None:
        """Stop playback, drain queued items, and close the managed device."""
        try:
            await self.interrupt()
        finally:
            try:
                await self._device_manager.close()
            except Exception:
                logger.exception("Error closing device during coordinator close")
            if self._running_task is not None:
                self._running_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await self._running_task
