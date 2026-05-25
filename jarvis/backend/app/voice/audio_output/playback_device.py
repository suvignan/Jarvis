"""Playback device implementations.

Provide a simple sounddevice-backed output provider when `sounddevice`
is installed. If `sounddevice` is not available, fall back to a noop
provider that drops audio but preserves timing and observability.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from queue import Queue, Empty
from typing import AsyncIterator

from .output_provider import AudioOutputProvider, NoopAudioOutputProvider

logger = logging.getLogger("playback_device")


class SoundDeviceOutputProvider(AudioOutputProvider):
    """An output provider that streams raw PCM int16 bytes to the sounddevice API.

    This implementation uses a background thread that consumes byte chunks
    from an asyncio-driven async iterator and writes them into the RawOutputStream.
    """

    def __init__(self) -> None:
        try:
            import sounddevice as sd  # type: ignore

            self._sd = sd
        except Exception:  # pragma: no cover - optional dependency
            raise

        self._stream = None
        self._worker_thread: threading.Thread | None = None
        self._queue: Queue[bytes] | None = None
        self._stop_event = threading.Event()

    async def open(self) -> None:
        loop = asyncio.get_running_loop()
        # Initialize queue and start stream in a thread
        self._queue = Queue()
        self._stop_event.clear()

        def _run_stream():
            try:
                samplerate = 16000
                channels = 1
                dtype = "int16"
                with self._sd.RawOutputStream(samplerate=samplerate, channels=channels, dtype=dtype) as s:
                    self._stream = s
                    while not self._stop_event.is_set():
                        try:
                            data = self._queue.get(timeout=0.1)
                        except Empty:
                            continue
                        try:
                            s.write(data)
                        except Exception:
                            logger.exception("Error writing to sounddevice stream")
                            break
            except Exception:
                logger.exception("SoundDeviceOutputProvider stream failed")

        self._worker_thread = threading.Thread(target=_run_stream, daemon=True)
        self._worker_thread.start()
        # allow thread to spin up
        await asyncio.sleep(0)

    async def close(self) -> None:
        self._stop_event.set()
        if self._worker_thread is not None:
            self._worker_thread.join(timeout=1.0)
        self._worker_thread = None
        self._queue = None

    async def play_stream(self, chunks: AsyncIterator[bytes], *, sample_rate: int, channels: int) -> None:
        if self._queue is None:
            raise RuntimeError("provider not opened")

        try:
            async for chunk in chunks:
                # push raw bytes to queue; block if queue grows too large
                # to provide backpressure to upstream
                # Use simple spin-wait to avoid blocking the event loop
                while True:
                    try:
                        self._queue.put(chunk, timeout=0.1)
                        break
                    except Exception:
                        if self._stop_event.is_set():
                            return
                        await asyncio.sleep(0)
                if self._stop_event.is_set():
                    return
        except asyncio.CancelledError:
            # interruption requested by coordinator
            return

    async def stop(self) -> None:
        # Immediately clear pending queued items and set stop
        if self._queue is not None:
            try:
                while True:
                    self._queue.get_nowait()
            except Empty:
                pass
        self._stop_event.set()


class BestEffortNoopProvider(NoopAudioOutputProvider):
    """A noop provider that logs when audio would be played."""

    async def play_stream(self, chunks: AsyncIterator[bytes], *, sample_rate: int, channels: int) -> None:
        async for chunk in chunks:
            # simulate consumption rate without blocking for long
            await asyncio.sleep(max(0.001, len(chunk) / (sample_rate * channels * 2)))
