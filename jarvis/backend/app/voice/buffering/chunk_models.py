"""Audio chunk models for Phase 3B.2 realtime buffering.

Why this file exists
- Central, lightweight typed models describing raw audio chunks and sequence
  metadata. Kept minimal and immutable to make buffering, timing and STT
  integration predictable.

Architectural responsibility
- Provide frozen data structures the rest of the pipeline can rely on.

Realtime considerations
- Include monotonic timestamps so latency math uses a monotonic clock.
- Keep payload as raw bytes for later encoding/decoding decisions.

Cancellation/latency
- Creation is synchronous and cheap; consumer/producer code carries
  cancellation and timing logic.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4
import time
from typing import Optional


@dataclass(frozen=True)
class RawAudioChunk:
    """Immutable raw audio chunk.

    Fields:
    - id: stable UUID for chunk tracing
    - samples: raw PCM bytes
    - sample_rate: samples per second (Hz)
    - num_channels: channel count
    - duration: seconds of audio represented
    - sequence_index: producer-assigned increasing index
    - start_time: monotonic time when chunk production began
    """

    id: str
    samples: bytes
    sample_rate: int
    num_channels: int
    duration: float
    sequence_index: int
    start_time: float

    @staticmethod
    def create(
        samples: bytes,
        sample_rate: int,
        num_channels: int,
        duration: float,
        sequence_index: int,
        id: Optional[str] = None,
    ) -> "RawAudioChunk":
        return RawAudioChunk(
            id=id or str(uuid4()),
            samples=samples,
            sample_rate=sample_rate,
            num_channels=num_channels,
            duration=duration,
            sequence_index=sequence_index,
            start_time=time.monotonic(),
        )


@dataclass(frozen=True)
class SequenceMetadata:
    """Lightweight sequence metadata to accompany a stream of chunks.

    - start_index: first sequence index emitted
    - last_index: last sequence index emitted
    - total_duration: summed duration across emitted chunks
    """

    start_index: int
    last_index: int
    total_duration: float
