"""Device acquisition and lifecycle management.

The DeviceManager selects and owns the chosen `AudioOutputProvider` instance.
It handles open/close, restart on error, and exposes a stable provider
object to orchestration layers.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from .output_provider import AudioOutputProvider, NoopAudioOutputProvider

logger = logging.getLogger("device_manager")


class DeviceManager:
    """Manage a single audio output device instance.

    The manager is intentionally minimal: it lazily constructs the provider
    on first open and can attempt a best-effort restart if the device fails.
    """

    def __init__(self, provider_factory=None) -> None:
        self._provider_factory = provider_factory or self._default_factory
        self._provider: AudioOutputProvider | None = None
        self._lock = asyncio.Lock()

    def _default_factory(self) -> AudioOutputProvider:
        try:
            from .playback_device import SoundDeviceOutputProvider

            return SoundDeviceOutputProvider()
        except Exception:
            logger.warning("sounddevice not available; using noop provider")
            return NoopAudioOutputProvider()

    async def acquire(self) -> AudioOutputProvider:
        async with self._lock:
            if self._provider is None:
                self._provider = self._provider_factory()
            return self._provider

    async def restart(self) -> None:
        async with self._lock:
            if self._provider is not None:
                try:
                    await self._provider.close()
                except Exception:
                    logger.exception("Error closing provider during restart")
            self._provider = self._provider_factory()

    async def close(self) -> None:
        async with self._lock:
            if self._provider is not None:
                try:
                    await self._provider.close()
                except Exception:
                    logger.exception("Error closing provider")
                self._provider = None
