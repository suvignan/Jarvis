"""Audio output provider abstraction.

Defines a minimal async-friendly provider interface for streaming PCM
to hardware. Implementations may use threads or native callbacks; the
interface keeps orchestration decoupled from platform details.
"""

from __future__ import annotations

from typing import AsyncIterator, Protocol


class AudioOutputProvider(Protocol):
    """Protocol for audio output implementations.

    Implementations must be interruption-safe and ensure no overlapping
    playback occurs when multiple streams are started.
    """

    async def open(self) -> None:
        """Open/acquire the output device. Non-blocking if possible."""

    async def close(self) -> None:
        """Close/release the device and flush buffered audio."""

    async def play_stream(
        self, chunks: AsyncIterator[bytes], *, sample_rate: int, channels: int
    ) -> None:
        """Consume an async iterator of raw PCM bytes and play them.

        The provider is responsible for writing bytes to the device in-order
        and returning once the stream completes or is interrupted.
        """

    async def stop(self) -> None:
        """Immediately stop current playback and flush/clear device buffers."""


class NoopAudioOutputProvider:
    """A no-op provider used for tests and when no hardware is available."""

    async def open(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def play_stream(self, chunks: AsyncIterator[bytes], *, sample_rate: int, channels: int) -> None:
        async for _ in chunks:
            # intentionally drop bytes to simulate playback
            continue

    async def stop(self) -> None:
        return None
