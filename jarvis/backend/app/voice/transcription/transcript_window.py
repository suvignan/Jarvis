"""Rolling transcription windows for incremental STT.

Why this file exists
- Maintain a bounded, decode-ready window of recent audio chunks for streaming
  transcription without letting memory grow unbounded.

Orchestration responsibility
- Accumulate incoming chunks, trim old audio when bounds are exceeded, and
  materialize a decode window as WAV bytes or a temp file for provider use.

Realtime implications
- Larger windows give the decoder more context but increase latency.
- Smaller windows respond faster but risk unstable or truncated hypotheses.

Stability tradeoffs
- This class keeps the most recent audio by default, which favors recent
  context and low latency over historical completeness.

Cancellation behavior
- Append/drain operations respect an optional cancellation token.

Latency implications
- Window state is kept in a deque so append/trim remains O(1).
"""
from __future__ import annotations

import io
import tempfile
import wave
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Iterable, List, Optional
from uuid import uuid4

from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink


@dataclass(slots=True)
class TranscriptWindowStats:
    dropped_chunks: int = 0
    appended_chunks: int = 0
    decoded_chunks: int = 0


class RollingTranscriptionWindow:
    """A bounded rolling window of audio chunks ready for decode."""

    def __init__(
        self,
        *,
        name: str = "transcription_window",
        max_chunks: int = 64,
        max_duration_seconds: float = 6.0,
        sample_rate: int = 16000,
        num_channels: int = 1,
        sample_width_bytes: int = 2,
        observability_sink: VoiceObservabilitySink | None = None,
    ) -> None:
        if max_chunks <= 0:
            raise ValueError("max_chunks must be greater than zero")
        if max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be greater than zero")
        self._name = name
        self._max_chunks = max_chunks
        self._max_duration_seconds = max_duration_seconds
        self._sample_rate = sample_rate
        self._num_channels = num_channels
        self._sample_width_bytes = sample_width_bytes
        self._chunks: Deque[RawAudioChunk] = deque()
        self._dropped_chunks = 0
        self._stats = TranscriptWindowStats()
        self._window_id = uuid4().hex
        self._sink = observability_sink or NoopVoiceObservability()
        self._created_at = monotonic_now()

    @property
    def name(self) -> str:
        return self._name

    @property
    def window_id(self) -> str:
        return self._window_id

    @property
    def max_chunks(self) -> int:
        return self._max_chunks

    @property
    def max_duration_seconds(self) -> float:
        return self._max_duration_seconds

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def num_channels(self) -> int:
        return self._num_channels

    @property
    def sample_width_bytes(self) -> int:
        return self._sample_width_bytes

    @property
    def dropped_chunks(self) -> int:
        return self._dropped_chunks

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    @property
    def duration_seconds(self) -> float:
        return sum(chunk.duration for chunk in self._chunks)

    @property
    def oldest_sequence_index(self) -> int | None:
        return self._chunks[0].sequence_index if self._chunks else None

    @property
    def newest_sequence_index(self) -> int | None:
        return self._chunks[-1].sequence_index if self._chunks else None

    @property
    def window_start_seconds(self) -> float:
        return self._chunks[0].start_time if self._chunks else self._created_at

    @property
    def window_end_seconds(self) -> float:
        if not self._chunks:
            return self._created_at
        last = self._chunks[-1]
        return last.start_time + last.duration

    def _emit_state(self, *, dropped_chunks: int = 0) -> None:
        try:
            self._sink.record_transcription_window(
                self._name,
                self.chunk_count,
                self.duration_seconds,
                maxsize=self._max_chunks,
                max_duration_seconds=self._max_duration_seconds,
                dropped_chunks=dropped_chunks,
            )
        except Exception:
            pass

    def append(self, chunk: RawAudioChunk, *, cancellation_token: CancellationToken | None = None) -> int:
        """Append a chunk and trim old audio if the window is full.

        Returns the number of chunks dropped from the left side of the window.
        """

        if cancellation_token is not None and cancellation_token.is_cancelled:
            cancellation_token.raise_if_cancelled()

        if chunk.sample_rate != self._sample_rate:
            raise ValueError(f"chunk sample_rate {chunk.sample_rate} does not match window sample_rate {self._sample_rate}")
        if chunk.num_channels != self._num_channels:
            raise ValueError(f"chunk channels {chunk.num_channels} do not match window channels {self._num_channels}")

        dropped = 0
        self._chunks.append(chunk)
        self._stats.appended_chunks += 1

        while self.chunk_count > self._max_chunks or self.duration_seconds > self._max_duration_seconds:
            self._chunks.popleft()
            dropped += 1

        if dropped:
            self._dropped_chunks += dropped
            self._stats.dropped_chunks += dropped

        self._emit_state(dropped_chunks=dropped)
        return dropped

    def extend(self, chunks: Iterable[RawAudioChunk], *, cancellation_token: CancellationToken | None = None) -> int:
        dropped = 0
        for chunk in chunks:
            dropped += self.append(chunk, cancellation_token=cancellation_token)
        return dropped

    def snapshot(self) -> list[RawAudioChunk]:
        return list(self._chunks)

    def drain(self, *, max_chunks: Optional[int] = None) -> list[RawAudioChunk]:
        drained: list[RawAudioChunk] = []
        while self._chunks and (max_chunks is None or len(drained) < max_chunks):
            drained.append(self._chunks.popleft())
        self._emit_state(dropped_chunks=0)
        return drained

    def clear(self) -> None:
        self._chunks.clear()
        self._emit_state(dropped_chunks=0)

    def is_ready_for_decode(self, *, min_chunks: int = 1, min_duration_seconds: float = 0.0) -> bool:
        return self.chunk_count >= min_chunks and self.duration_seconds >= min_duration_seconds

    def to_pcm_bytes(self) -> bytes:
        return b"".join(chunk.samples for chunk in self._chunks)

    def to_wav_bytes(self) -> bytes:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(self._num_channels)
            wav_file.setsampwidth(self._sample_width_bytes)
            wav_file.setframerate(self._sample_rate)
            wav_file.writeframes(self.to_pcm_bytes())
        return buffer.getvalue()

    def materialize_wav_file(self, *, directory: Path | None = None, prefix: str | None = None) -> Path:
        temp_dir = str(directory) if directory is not None else None
        handle = tempfile.NamedTemporaryFile(delete=False, suffix=".wav", prefix=(prefix or f"{self._name}_"), dir=temp_dir)
        handle.close()
        wav_path = Path(handle.name)
        wav_path.write_bytes(self.to_wav_bytes())
        return wav_path

    async def aclose(self) -> None:
        self.clear()
