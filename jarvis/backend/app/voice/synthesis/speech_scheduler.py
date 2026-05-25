"""Speech scheduling for conversational playback pacing.

Why this file exists
- Coordinates the playback of audio chunks to maintain natural conversational
  timing rather than machine-like rapid-fire playback.

Orchestration responsibility
- Dequeue playback items, apply scheduling decisions, and emit playback timing
  events that coordinate with the playback infrastructure.

Audio timing implications
- Scheduler uses chunk boundaries and audio duration to decide pacing.
  Sentence boundaries get natural pauses; clause boundaries get minimal gaps.

Interruption implications
- Scheduler respects cancellation tokens and stops immediately on interrupt.

Playback ordering tradeoffs
- Strict FIFO from queue. No reordering or prioritization.

Latency implications
- Scheduler minimizes latency from chunk queuing to playback start (<10ms target).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError
from app.voice.generation.token_models import SentenceBoundaryReason
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink

from .playback_coordinator import PlaybackCoordinator
from .playback_queue import PlaybackQueue
from .synthesis_models import PlaybackEvent, PlaybackMetadata


@dataclass(slots=True)
class SpeechSchedulerConfig:
    """Tuning knobs for playback pacing."""

    min_silence_between_chunks_ms: int = 50  # 50ms between chunks
    sentence_boundary_pause_ms: int = 200  # 200ms after sentence
    clause_boundary_pause_ms: int = 100  # 100ms after clause
    max_queue_wait_ms: int = 100  # Max wait before forcing playback start


class SpeechScheduler:
    """Coordinate playback timing and conversational cadence.

    This scheduler:
    - Dequeues audio chunks
    - Applies conversational pacing via scheduling delays
    - Emits playback events to downstream audio infrastructure
    - Respects interruptions
    """

    def __init__(
        self,
        playback_queue: PlaybackQueue,
        playback_coordinator: PlaybackCoordinator,
        *,
        config: SpeechSchedulerConfig | None = None,
        observability_sink: VoiceObservabilitySink | None = None,
        name: str = "speech_scheduler",
    ) -> None:
        self._queue = playback_queue
        self._coordinator = playback_coordinator
        self._config = config or SpeechSchedulerConfig()
        self._sink = observability_sink or NoopVoiceObservability()
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    async def aclose(self) -> None:
        """Close scheduler and dependent resources."""
        await self._queue.close()

    async def play_from_queue(
        self,
        *,
        cancellation_token: CancellationToken | None = None,
    ) -> AsyncIterator[PlaybackEvent]:
        """Dequeue and schedule audio for playback.

        Yields PlaybackEvent at appropriate pacing intervals.
        """
        started_at = monotonic_now()
        first_chunk_at: float | None = None
        chunk_count = 0
        last_chunk_boundary_reason: SentenceBoundaryReason | None = None

        try:
            while True:
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise PipelineCancelledError(cancellation_token.reason or "playback cancelled")

                try:
                    # Wait for next chunk with timeout
                    try:
                        item = await asyncio.wait_for(
                            self._queue.dequeue(cancellation_token=cancellation_token),
                            timeout=self._config.max_queue_wait_ms / 1000.0,
                        )
                    except asyncio.TimeoutError:
                        # Timeout is not an error; continue waiting
                        continue

                except Exception as exc:
                    if "closed" in str(exc).lower():
                        break
                    raise

                chunk_count += 1
                chunk_now = monotonic_now()

                if first_chunk_at is None:
                    first_chunk_at = chunk_now
                    self._coordinator.begin_playback(
                        session_id=None,
                        conversation_id=item.synthesis_request.conversation_id,
                        turn_id=item.synthesis_request.turn_id,
                    )
                    try:
                        self._sink.record_latency(
                            "playback.startup_latency",
                            chunk_now - started_at,
                            stage_name=self._name,
                        )
                    except Exception:
                        pass

                # Determine pacing delay based on previous boundary
                delay_ms = self._config.min_silence_between_chunks_ms
                if last_chunk_boundary_reason == SentenceBoundaryReason.PUNCTUATION:
                    delay_ms = self._config.sentence_boundary_pause_ms
                elif last_chunk_boundary_reason == SentenceBoundaryReason.CLAUSE:
                    delay_ms = self._config.clause_boundary_pause_ms

                # Apply delay if not first chunk
                if chunk_count > 1 and delay_ms > 0:
                    await asyncio.sleep(delay_ms / 1000.0)

                # Record playback event
                self._coordinator.record_chunk_queued(1, item.audio_chunk.duration_seconds)

                try:
                    self._sink.record_queue_depth(
                        self._queue.name,
                        self._queue.current_size,
                        maxsize=self._queue._maxsize,
                    )
                except Exception:
                    pass

                # Emit playback event
                event = PlaybackEvent(
                    event_type="chunk",
                    audio_chunk=item.audio_chunk,
                    timestamp_monotonic=monotonic_now(),
                    queue_depth=self._queue.current_size,
                    latency_seconds=monotonic_now() - chunk_now,
                    interruption=item.audio_chunk.interruption,
                )

                try:
                    self._sink.record_sentence_cadence(
                        self._name,
                        1 / self._config.min_silence_between_chunks_ms if self._config.min_silence_between_chunks_ms > 0 else 0.0,
                        chunk_index=chunk_count,
                        buffer_size=item.audio_chunk.audio_samples_count,
                        boundary_reason=last_chunk_boundary_reason.value if last_chunk_boundary_reason else "unknown",
                    )
                except Exception:
                    pass

                self._coordinator.record_chunk_played(1)
                yield event

                # Extract boundary reason from the chunk's original context
                if hasattr(item.synthesis_request, "metadata"):
                    last_chunk_boundary_reason = item.synthesis_request.metadata.get(
                        "boundary_reason"
                    )

                if item.audio_chunk.is_final:
                    break

        except PipelineCancelledError:
            raise
        finally:
            elapsed = max(0.0, monotonic_now() - started_at)
            try:
                self._sink.record_generation_timing(
                    f"{self._name}.playback_complete",
                    elapsed,
                    chunk_count=chunk_count,
                )
            except Exception:
                pass
            self._coordinator.complete_playback()
