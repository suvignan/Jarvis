"""SoundDevice-backed microphone streaming provider."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from queue import Empty, Full, Queue
from typing import Any

from app.core.config import AppSettings
from app.core.exceptions import ExternalServiceError
from app.core.logger import get_logger
from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError


@dataclass(slots=True)
class _QueuedMicChunk:
	chunk: RawAudioChunk


class SoundDeviceMicrophoneProvider:
	"""Yield PCM chunks from the local microphone using ``sounddevice``.

	The provider keeps a bounded thread-safe queue so the callback thread never
	blocks indefinitely. If the queue fills, the oldest chunk is dropped.
	"""

	def __init__(self, settings: AppSettings, *, max_buffer_chunks: int = 32, name: str = "microphone_input") -> None:
		self._settings = settings
		self._name = name
		self._logger = get_logger(self.__class__.__name__)
		self._max_buffer_chunks = max(1, max_buffer_chunks)
		self._queue: Queue[_QueuedMicChunk | object] = Queue(maxsize=self._max_buffer_chunks)
		self._sequence_index = 0
		self._closed = False
		self._stop_marker = object()
		self._dropped_chunks = 0

	@property
	def dropped_chunks(self) -> int:
		return self._dropped_chunks

	async def stream(self, *, cancellation_token: CancellationToken | None = None):
		try:
			import sounddevice as sd  # type: ignore[import-not-found]
		except ModuleNotFoundError as exc:
			raise ExternalServiceError(
				"Live microphone capture requires the optional 'sounddevice' package. "
				"Install it to enable streaming input."
			) from exc

		def _push_chunk(indata: Any, frames: int, _time: Any, status: Any) -> None:
			if status:
				self._logger.warning("Microphone capture status: %s", status)
			duration_seconds = frames / float(self._settings.audio_sample_rate)
			chunk = RawAudioChunk.create(
				samples=bytes(indata),
				sample_rate=self._settings.audio_sample_rate,
				num_channels=self._settings.audio_channels,
				duration=duration_seconds,
				sequence_index=self._sequence_index,
			)
			self._sequence_index += 1
			payload = _QueuedMicChunk(chunk=chunk)
			try:
				self._queue.put_nowait(payload)
			except Full:
				try:
					self._queue.get_nowait()
				except Empty:
					pass
				try:
					self._queue.put_nowait(payload)
				except Full:
					self._dropped_chunks += 1

		try:
			with sd.RawInputStream(
				samplerate=self._settings.audio_sample_rate,
				channels=self._settings.audio_channels,
				dtype="int16",
				device=self._settings.microphone_device_index,
				callback=_push_chunk,
			):
				while True:
					if cancellation_token is not None and cancellation_token.is_cancelled:
						raise PipelineCancelledError(cancellation_token.reason or "microphone capture cancelled")
					try:
						payload = await asyncio.to_thread(self._queue.get, True, 0.1)
					except TypeError:
						payload = await asyncio.to_thread(self._queue.get)
					if payload is self._stop_marker:
						break
					if isinstance(payload, _QueuedMicChunk):
						yield payload.chunk
		except PipelineCancelledError:
			raise
		except Exception as exc:  # noqa: BLE001 - normalized for the pipeline boundary
			raise ExternalServiceError(f"Microphone capture failed: {exc}") from exc

	async def aclose(self) -> None:
		if self._closed:
			return
		self._closed = True
		try:
			self._queue.put_nowait(self._stop_marker)
		except Full:
			try:
				self._queue.get_nowait()
			except Empty:
				pass
			try:
				self._queue.put_nowait(self._stop_marker)
			except Full:
				return
