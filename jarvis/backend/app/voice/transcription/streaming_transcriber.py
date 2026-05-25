"""Realtime streaming transcription orchestration.

Why this file exists
- Glue together audio chunk intake, rolling transcription windows, provider
  decoding, transcript stabilization, and observability.

Orchestration responsibility
- Consume audio chunks from the bounded queue, feed them into the rolling
  transcription window, request partial/final decodes, and yield stabilized
  transcript events.

Realtime implications
- Uses incremental decodes to reduce perceived latency while still keeping a
  bounded window and cooperative cancellation semantics.

Stability tradeoffs
- More frequent decode passes surface updates faster but can increase revision
  churn. The stabilizer avoids emitting every noisy hypothesis.

Cancellation behavior
- The transcriber checks the shared cancellation token before every decode and
  exits promptly on queue shutdown or interruption.

Latency implications
- Decode intervals are configurable so the caller can tune responsiveness vs
  compute cost.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import AsyncIterator, Iterable, Optional

from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.buffering.queue import BoundedAsyncQueue, QueueClosedError
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink

from .stt_provider import StreamingSTTProvider
from .transcript_models import FinalTranscriptEvent, PartialTranscriptEvent, TranscriptStreamItem
from .transcript_stabilizer import TranscriptStabilizer
from .transcript_window import RollingTranscriptionWindow


@dataclass(slots=True)
class StreamingTranscriberConfig:
    decode_interval_seconds: float = 0.25
    min_chunks_per_decode: int = 2
    min_duration_per_decode_seconds: float = 0.0
    flush_final_window: bool = True


class StreamingTranscriber:
    """Convert realtime audio chunks into stabilized transcript events."""

    def __init__(
        self,
        provider: StreamingSTTProvider,
        *,
        window: RollingTranscriptionWindow | None = None,
        stabilizer: TranscriptStabilizer | None = None,
        config: StreamingTranscriberConfig | None = None,
        name: str = "streaming_transcriber",
        observability_sink: VoiceObservabilitySink | None = None,
    ) -> None:
        self._provider = provider
        self._window = window or RollingTranscriptionWindow()
        self._stabilizer = stabilizer or TranscriptStabilizer()
        self._config = config or StreamingTranscriberConfig()
        self._name = name
        self._sink = observability_sink or NoopVoiceObservability()
        self._started_at = monotonic_now()
        self._partial_events = 0
        self._decoded_chars = 0
        self._last_decode_at = self._started_at
        self._last_partial_at = self._started_at

    @property
    def window(self) -> RollingTranscriptionWindow:
        return self._window

    @property
    def stabilizer(self) -> TranscriptStabilizer:
        return self._stabilizer

    @property
    def partial_events(self) -> int:
        return self._partial_events

    async def aclose(self) -> None:
        await self._window.aclose()
        await self._provider.aclose()

    async def transcribe_stream(
        self,
        audio_queue: BoundedAsyncQueue[RawAudioChunk],
        *,
        cancellation_token: CancellationToken | None = None,
    ) -> AsyncIterator[TranscriptStreamItem]:
        try:
            while True:
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise PipelineCancelledError(cancellation_token.reason or "transcription cancelled")

                try:
                    chunk = await audio_queue.dequeue(cancellation_token=cancellation_token)
                except QueueClosedError:
                    break
                except PipelineCancelledError:
                    break

                dropped = self._window.append(chunk, cancellation_token=cancellation_token)
                if dropped:
                    try:
                        self._sink.record_dropped_chunks(self._window.name, dropped, reason="transcription_window_trim")
                    except Exception:
                        pass

                try:
                    self._sink.record_transcription_window(
                        self._window.name,
                        self._window.chunk_count,
                        self._window.duration_seconds,
                        maxsize=self._window.max_chunks,
                        max_duration_seconds=self._window.max_duration_seconds,
                        dropped_chunks=dropped,
                    )
                except Exception:
                    pass

                should_decode = (
                    self._window.is_ready_for_decode(
                        min_chunks=self._config.min_chunks_per_decode,
                        min_duration_seconds=self._config.min_duration_per_decode_seconds,
                    )
                    and (monotonic_now() - self._last_decode_at >= self._config.decode_interval_seconds)
                )

                if should_decode:
                    async for event in self._decode_and_stabilize(final=False, cancellation_token=cancellation_token):
                        yield event

            if self._config.flush_final_window and self._window.chunk_count > 0:
                async for event in self._decode_and_stabilize(final=True, cancellation_token=cancellation_token):
                    yield event
        except PipelineCancelledError as exc:
            try:
                self._sink.record_interruption_timing(self._name, monotonic_now() - self._started_at, reason=str(exc))
            except Exception:
                pass
            raise
        finally:
            await self.aclose()

    async def _decode_and_stabilize(
        self,
        *,
        final: bool,
        cancellation_token: CancellationToken | None,
    ) -> AsyncIterator[TranscriptStreamItem]:
        decode_started_at = monotonic_now()
        hypothesis = await self._provider.decode_window(
            self._window,
            final=final,
            cancellation_token=cancellation_token,
        )
        decode_finished_at = monotonic_now()
        self._last_decode_at = decode_finished_at

        try:
            self._sink.record_stt_decode_latency(
                self._provider.provider_name,
                hypothesis.timing.decode_latency_seconds,
                is_partial=not final,
                transcript_length=len(hypothesis.text),
            )
            self._sink.record_transcription_window(
                self._window.name,
                self._window.chunk_count,
                self._window.duration_seconds,
                maxsize=self._window.max_chunks,
                max_duration_seconds=self._window.max_duration_seconds,
                dropped_chunks=0,
            )
        except Exception:
            pass

        events = self._stabilizer.stabilize(hypothesis)
        for event in events:
            if isinstance(event, PartialTranscriptEvent):
                self._partial_events += 1
                interval_seconds = max(0.0, monotonic_now() - self._last_partial_at)
                self._last_partial_at = monotonic_now()
                try:
                    self._sink.record_partial_transcript_frequency(self._name, self._partial_events, interval_seconds=interval_seconds)
                except Exception:
                    pass
            if isinstance(event, FinalTranscriptEvent):
                pass

            self._decoded_chars = max(self._decoded_chars, len(event.text))
            elapsed = max(0.001, monotonic_now() - self._started_at)
            chars_per_second = self._decoded_chars / elapsed
            try:
                self._sink.record_transcription_throughput(self._name, chars_per_second)
                self._sink.record_transcript_revision(
                    self._stabilizer.name,
                    self._stabilizer.revision_count,
                    len(self._stabilizer.stable_prefix.split()),
                    max(0, len(hypothesis.text.split()) - len(self._stabilizer.stable_prefix.split())),
                )
            except Exception:
                pass

            yield event
