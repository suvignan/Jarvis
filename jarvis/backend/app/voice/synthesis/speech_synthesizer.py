"""Speech synthesis orchestration for realtime conversational output.

Why this file exists
- Own the end-to-end synthesis flow from finalized response chunks to
  queued playback items, coordinating with providers, queues, and schedulers.

Orchestration responsibility
- Convert generation outputs into synthesis requests, manage provider streaming,
  coordinate buffering, and propagate interruptions.

Audio timing implications
- The synthesizer tracks first-chunk latency and total synthesis duration,
  making timing observable at the provider boundary.

Interruption implications
- Cancellation tokens propagate to the provider. Provider stoppage immediately
  stops chunk emission.

Playback ordering tradeoffs
- FIFO ordering from generation is preserved strictly through synthesis
  and queuing.

Latency implications
- Bounded queue (16 items) and streaming provider prevent unbounded memory
  or synthesis blocking.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass

from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError
from app.voice.generation.token_models import FinalizedResponseChunk
from app.voice.observability.interfaces import NoopVoiceObservability, VoiceObservabilitySink

from .playback_queue import PlaybackQueue
from .synthesis_models import SynthesisRequest, SynthesizedAudioChunk, SynthesisStrategy
from .tts_provider import StreamingTTSProvider


@dataclass(slots=True)
class SpeechSynthesizerConfig:
    """Tuning knobs for synthesis orchestration."""

    playback_queue_size: int = 16
    max_playback_audio_seconds: float = 5.0
    synthesis_strategy: SynthesisStrategy = SynthesisStrategy.STREAM
    require_final_chunk: bool = True


class SpeechSynthesizer:
    """Orchestrate synthesis from response chunks to playback queue."""

    def __init__(
        self,
        provider: StreamingTTSProvider,
        *,
        config: SpeechSynthesizerConfig | None = None,
        observability_sink: VoiceObservabilitySink | None = None,
        name: str = "speech_synthesizer",
    ) -> None:
        self._provider = provider
        self._config = config or SpeechSynthesizerConfig()
        self._sink = observability_sink or NoopVoiceObservability()
        self._name = name
        self._playback_queue = PlaybackQueue(
            maxsize=self._config.playback_queue_size,
            max_audio_seconds=self._config.max_playback_audio_seconds,
            name=f"{self._name}.playback_queue",
            observability=self._sink,
        )

    @property
    def name(self) -> str:
        return self._name

    @property
    def playback_queue(self) -> PlaybackQueue:
        return self._playback_queue

    async def aclose(self) -> None:
        """Close and cleanup resources."""
        provider_aclose = getattr(self._provider, "aclose", None)
        if provider_aclose is not None and not isinstance(self._provider, type) and callable(provider_aclose):
            result = provider_aclose()
            if inspect.isawaitable(result):
                await result
        await self._playback_queue.close()

    async def synthesize_from_chunk(
        self,
        response_chunk: FinalizedResponseChunk,
        *,
        conversation_id: str | None = None,
        turn_id: str | None = None,
        speaker_id: int | None = None,
        cancellation_token: CancellationToken | None = None,
    ) -> AsyncIterator[SynthesizedAudioChunk]:
        """Synthesize a single response chunk to audio.

        Yields synthesized audio chunks and queues them for playback.
        """
        synthesis_request = SynthesisRequest(
            text=response_chunk.text,
            request_id=None,
            chunk_index=response_chunk.chunk_index,
            conversation_id=conversation_id,
            turn_id=turn_id,
            provider_name=self._provider.provider_name,
            model_name=response_chunk.model_name or self._provider.default_model,
            speaker_id=speaker_id or self._provider.default_speaker_id,
            synthesis_strategy=self._config.synthesis_strategy,
            generation_timing=response_chunk.timing,
            interruption=response_chunk.interruption,
        )

        started_at = monotonic_now()
        first_chunk_at: float | None = None
        chunk_count = 0
        audio_duration = 0.0

        try:
            async for audio_chunk in self._provider.synthesize_streaming(
                synthesis_request,
                cancellation_token=cancellation_token,
            ):
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise PipelineCancelledError(cancellation_token.reason or "synthesis cancelled")

                if first_chunk_at is None:
                    first_chunk_at = monotonic_now()
                    try:
                        self._sink.record_generation_timing(
                            f"{self._name}.provider",
                            monotonic_now() - started_at,
                            first_token_latency_seconds=first_chunk_at - started_at,
                        )
                    except Exception:
                        pass

                chunk_count += 1
                audio_duration += audio_chunk.duration_seconds

                # Queue for playback
                try:
                    await self._playback_queue.enqueue(
                        synthesis_request,
                        audio_chunk,
                        cancellation_token=cancellation_token,
                    )
                except PipelineCancelledError:
                    raise

                # Record synthesis timing
                try:
                    self._sink.record_latency(
                        "synthesis.chunk",
                        monotonic_now() - started_at,
                        stage_name=self._name,
                    )
                except Exception:
                    pass

                yield audio_chunk

        except PipelineCancelledError:
            raise
        finally:
            elapsed = max(0.0, monotonic_now() - started_at)
            try:
                self._sink.record_generation_timing(
                    f"{self._name}.complete",
                    elapsed,
                    chunk_count=chunk_count,
                )
                if elapsed > 0.0 and audio_duration > 0.0:
                    self._sink.record_generation_throughput(
                        self._name,
                        chars_per_second=len(synthesis_request.text) / elapsed,
                        chunk_count=chunk_count,
                    )
            except Exception:
                pass

    async def synthesize_batch(
        self,
        response_chunks: list[FinalizedResponseChunk],
        *,
        conversation_id: str | None = None,
        turn_id: str | None = None,
        speaker_id: int | None = None,
        cancellation_token: CancellationToken | None = None,
    ) -> AsyncIterator[SynthesizedAudioChunk]:
        """Synthesize multiple response chunks, batching text.

        Useful for bundling multiple small chunks into a single TTS call.
        """
        if not response_chunks:
            return

        # Batch text from all chunks
        batched_text = " ".join(chunk.text.strip() for chunk in response_chunks if chunk.text.strip())
        if not batched_text:
            return

        # Create single synthesis request for batch
        synthesis_request = SynthesisRequest(
            text=batched_text,
            request_id=None,
            chunk_index=response_chunks[0].chunk_index,
            chunk_count_total=len(response_chunks),
            conversation_id=conversation_id,
            turn_id=turn_id,
            provider_name=self._provider.provider_name,
            model_name=response_chunks[0].model_name or self._provider.default_model,
            speaker_id=speaker_id or self._provider.default_speaker_id,
            synthesis_strategy=SynthesisStrategy.BATCH,
            generation_timing=response_chunks[0].timing,
            interruption=response_chunks[0].interruption,
        )

        started_at = monotonic_now()
        first_chunk_at: float | None = None
        chunk_count = 0

        try:
            async for audio_chunk in self._provider.synthesize_streaming(
                synthesis_request,
                cancellation_token=cancellation_token,
            ):
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise PipelineCancelledError(cancellation_token.reason or "synthesis cancelled")

                if first_chunk_at is None:
                    first_chunk_at = monotonic_now()

                chunk_count += 1

                # Queue for playback
                try:
                    await self._playback_queue.enqueue(
                        synthesis_request,
                        audio_chunk,
                        cancellation_token=cancellation_token,
                    )
                except PipelineCancelledError:
                    raise

                yield audio_chunk

        except PipelineCancelledError:
            raise
        finally:
            elapsed = max(0.0, monotonic_now() - started_at)
            try:
                self._sink.record_generation_timing(
                    f"{self._name}.batch_complete",
                    elapsed,
                    chunk_count=chunk_count,
                )
            except Exception:
                pass
