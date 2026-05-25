"""PCM player: adapt synthesized chunks into provider stream.

The PCMPlayer is responsible for converting `SynthesizedAudioChunk` items
into a raw-bytes async iterator consumed by an `AudioOutputProvider`.
It enforces ordering, ensures no overlap, and is interruption-aware.
"""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

from app.voice.coordination.primitives import CancellationToken
from .output_provider import AudioOutputProvider
from .playback_metrics import PlaybackMetrics


class PCMPlayer:
    def __init__(self, provider: AudioOutputProvider, *, metrics: PlaybackMetrics | None = None) -> None:
        self._provider = provider
        self._metrics = metrics or PlaybackMetrics()
        self._lock = asyncio.Lock()

    async def play_chunks(self, chunks: AsyncIterator[bytes], *, token: CancellationToken | None = None) -> None:
        """Play a stream of raw PCM byte chunks via the provider.

        Ensures that only one concurrent call to `play_chunks` actively writes
        to the device to prevent overlapping audio. Honor the cancellation token
        by stopping early when `token.is_cancelled`.
        """

        async with self._lock:
            await self._provider.open()

            async def _byte_iterator() -> AsyncIterator[bytes]:
                async for chunk in chunks:
                    if token is not None and token.is_cancelled:
                        return
                    yield chunk

            try:
                await self._provider.play_stream(_byte_iterator(), sample_rate=16000, channels=1)
            finally:
                # Best-effort stop to ensure device buffers flush/clear
                try:
                    await self._provider.stop()
                except Exception:
                    pass
                try:
                    await self._provider.close()
                except Exception:
                    pass
