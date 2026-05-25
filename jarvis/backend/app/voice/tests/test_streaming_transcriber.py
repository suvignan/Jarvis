"""Async tests for the realtime streaming STT orchestration."""

from __future__ import annotations

import asyncio

from app.voice.buffering.chunk_models import RawAudioChunk
from app.voice.buffering.queue import BoundedAsyncQueue
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationTokenSource, PipelineCancelledError
from app.voice.transcription import (
    FinalTranscriptEvent,
    PartialTranscriptEvent,
    RollingTranscriptionWindow,
    StreamingTranscriber,
    StreamingTranscriberConfig,
    TranscriptConfidence,
    TranscriptHypothesis,
    TranscriptTiming,
    TranscriptStabilizer,
)


class FakeStreamingProvider:
    provider_name = "fake.provider"

    async def decode_window(self, window, *, final: bool = False, cancellation_token=None):
        if cancellation_token is not None and cancellation_token.is_cancelled:
            raise PipelineCancelledError(cancellation_token.reason or "cancelled")

        await asyncio.sleep(0)

        if final:
            text = "hello world"
        elif window.chunk_count < 2:
            text = "hello"
        else:
            text = "hello wor"

        now = monotonic_now()
        return TranscriptHypothesis(
            text=text,
            is_final=final,
            confidence=TranscriptConfidence(score=0.9, provider_name=self.provider_name, token_count=len(text.split())),
            timing=TranscriptTiming(
                window_start_seconds=window.window_start_seconds,
                window_end_seconds=window.window_end_seconds,
                decode_started_at=now,
                decode_finished_at=now,
            ),
            chunk_count=window.chunk_count,
            window_name=window.name,
            chunk_start_index=window.oldest_sequence_index,
            chunk_end_index=window.newest_sequence_index,
        )

    async def aclose(self):
        return None


def _chunk(sequence_index: int) -> RawAudioChunk:
    return RawAudioChunk.create(
        samples=b"\x00\x00" * 160,
        sample_rate=16000,
        num_channels=1,
        duration=0.01,
        sequence_index=sequence_index,
    )


def test_streaming_transcriber_emits_partial_and_final_events() -> None:
    async def _run() -> None:
        queue = BoundedAsyncQueue[RawAudioChunk](maxsize=8)
        provider = FakeStreamingProvider()
        window = RollingTranscriptionWindow(max_chunks=8, max_duration_seconds=1.0)
        transcriber = StreamingTranscriber(
            provider,
            window=window,
            stabilizer=TranscriptStabilizer(),
            config=StreamingTranscriberConfig(decode_interval_seconds=0.0, min_chunks_per_decode=1, flush_final_window=True),
        )

        for index in range(3):
            await queue.enqueue(_chunk(index))
        await queue.close()

        events = [event async for event in transcriber.transcribe_stream(queue)]

        assert any(isinstance(event, PartialTranscriptEvent) for event in events)
        assert any(isinstance(event, FinalTranscriptEvent) for event in events)
        assert events[-1].text == "hello world"
        assert transcriber.stabilizer.revision_count >= 1

    asyncio.run(_run())


def test_streaming_transcriber_stops_on_cancellation() -> None:
    async def _run() -> None:
        queue = BoundedAsyncQueue[RawAudioChunk](maxsize=8)
        provider = FakeStreamingProvider()
        window = RollingTranscriptionWindow(max_chunks=8, max_duration_seconds=1.0)
        cts = CancellationTokenSource()
        transcriber = StreamingTranscriber(
            provider,
            window=window,
            stabilizer=TranscriptStabilizer(),
            config=StreamingTranscriberConfig(decode_interval_seconds=0.0, min_chunks_per_decode=1, flush_final_window=False),
        )

        async def produce() -> None:
            for index in range(20):
                if cts.token.is_cancelled:
                    break
                await queue.enqueue(_chunk(index), cancellation_token=cts.token)
                await asyncio.sleep(0.005)
            await queue.close()

        events: list[object] = []

        async def consume() -> None:
            async for event in transcriber.transcribe_stream(queue, cancellation_token=cts.token):
                events.append(event)

        producer_task = asyncio.create_task(produce())
        consumer_task = asyncio.create_task(consume())

        await asyncio.sleep(0.03)
        cts.cancel("test cancel")

        await producer_task
        try:
            await consumer_task
        except PipelineCancelledError:
            pass

        assert any(isinstance(event, PartialTranscriptEvent) for event in events)
        assert cts.token.is_cancelled

    asyncio.run(_run())
