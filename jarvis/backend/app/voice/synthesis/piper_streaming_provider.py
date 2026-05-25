"""Piper-backed streaming provider for the voice synthesis runtime.

Why this file exists
- Wrap the Piper TTS system in a voice-oriented audio stream so
  the synthesis pipeline can stay focused on orchestration rather than
  TTS engine details.

Orchestration responsibility
- Translate Piper synthesis into typed audio events and propagate
  cancellation promptly.

Audio timing implications
- The adapter records synthesis timing at the provider boundary so
  first-chunk and completion timing stay visible.

Interruption implications
- A shared cancellation token short-circuits the async stream and allows
  the underlying synthesis to shut down cleanly.

Playback ordering tradeoffs
- The adapter does not reshape or batch audio. It only transports chunks
  and completion metadata.

Latency implications
- The wrapper is intentionally thin so it does not add meaningful delay
  on top of Piper's own synthesis cadence.
"""

from __future__ import annotations

import asyncio
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError

from .synthesis_models import AudioFormat, SynthesizedAudioChunk, SynthesisTiming, SynthesisRequest
from .tts_provider import StreamingTTSProvider


class PiperStreamingProvider(StreamingTTSProvider):
    """Adapt Piper TTS into the synthesis audio stream."""

    provider_name = "piper"

    def __init__(
        self,
        piper_executable: str | Path,
        model_path: str | Path,
        *,
        sample_rate_hz: int = 16000,
        speaker_id: int | None = None,
        name: str = "piper_streaming_provider",
    ) -> None:
        self._piper_executable = Path(piper_executable)
        self._model_path = Path(model_path)
        self._sample_rate_hz = sample_rate_hz
        self._default_speaker_id = speaker_id or 0
        self._name = name

        if not self._piper_executable.exists():
            raise FileNotFoundError(f"Piper executable not found: {self._piper_executable}")
        if not self._model_path.exists():
            raise FileNotFoundError(f"Piper model not found: {self._model_path}")

    @property
    def default_model(self) -> str:
        return str(self._model_path.stem)

    @property
    def default_speaker_id(self) -> int:
        return self._default_speaker_id

    async def synthesize_streaming(
        self,
        request: SynthesisRequest,
        *,
        cancellation_token: CancellationToken | None = None,
    ) -> AsyncIterator[SynthesizedAudioChunk]:
        """Stream audio chunks synthesized by Piper.

        Piper is invoked as a subprocess that reads text on stdin and
        produces WAV data on stdout. We read the WAV frames and chunk them
        into streaming audio events.
        """
        started_at = monotonic_now()
        first_chunk_at: float | None = None
        chunk_index = 0
        accumulated_audio = b""

        # Piper command line
        cmd = [
            str(self._piper_executable),
            "--model",
            str(self._model_path),
            "--speaker",
            str(request.speaker_id or self._default_speaker_id),
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except Exception as exc:
            raise RuntimeError(f"Failed to start Piper: {exc}") from exc

        try:
            # Send text to Piper stdin
            if process.stdin:
                try:
                    process.stdin.write(request.text.encode("utf-8"))
                    await process.stdin.drain()
                    process.stdin.close()
                except Exception as exc:
                    raise RuntimeError(f"Failed to write to Piper stdin: {exc}") from exc

            # Read audio chunks from Piper stdout
            chunk_size = 4096  # Read in 4KB chunks
            while True:
                if cancellation_token is not None and cancellation_token.is_cancelled:
                    raise PipelineCancelledError(cancellation_token.reason or "synthesis cancelled")

                try:
                    audio_data = await asyncio.wait_for(
                        process.stdout.read(chunk_size),  # type: ignore
                        timeout=5.0,
                    )
                except asyncio.TimeoutError:
                    raise RuntimeError("Piper synthesis timeout") from None

                if not audio_data:
                    break

                accumulated_audio += audio_data

                # Emit chunks every ~100ms of audio (1600 PCM16 samples)
                samples_per_chunk = int(self._sample_rate_hz * 0.1)  # 100ms
                bytes_per_chunk = samples_per_chunk * 2  # PCM16 = 2 bytes per sample

                while len(accumulated_audio) >= bytes_per_chunk:
                    if first_chunk_at is None:
                        first_chunk_at = monotonic_now()

                    chunk_audio = accumulated_audio[:bytes_per_chunk]
                    accumulated_audio = accumulated_audio[bytes_per_chunk:]

                    chunk_duration = samples_per_chunk / self._sample_rate_hz
                    timing = SynthesisTiming(
                        synthesis_started_at=started_at,
                        first_chunk_at=first_chunk_at,
                        last_chunk_at=monotonic_now(),
                        chunk_count=chunk_index + 1,
                        audio_samples_count=samples_per_chunk,
                        audio_duration_seconds=chunk_duration,
                    )

                    yield SynthesizedAudioChunk(
                        audio_bytes=chunk_audio,
                        chunk_index=chunk_index,
                        audio_format=AudioFormat.PCM_16KHZ_MONO,
                        sample_rate_hz=self._sample_rate_hz,
                        channel_count=1,
                        duration_seconds=chunk_duration,
                        provider_name=self.provider_name,
                        model_name=request.model_name or self.default_model,
                        speaker_id=request.speaker_id or self._default_speaker_id,
                        is_final=False,
                        request_id=request.request_id,
                        timing=timing,
                        interruption=request.interruption,
                    )
                    chunk_index += 1

            # Emit final chunk (may be smaller)
            if accumulated_audio:
                samples_count = len(accumulated_audio) // 2
                chunk_duration = samples_count / self._sample_rate_hz
                timing = SynthesisTiming(
                    synthesis_started_at=started_at,
                    first_chunk_at=first_chunk_at or monotonic_now(),
                    last_chunk_at=monotonic_now(),
                    completed_at=monotonic_now(),
                    chunk_count=chunk_index + 1,
                    audio_samples_count=samples_count,
                    audio_duration_seconds=chunk_duration,
                )

                yield SynthesizedAudioChunk(
                    audio_bytes=accumulated_audio,
                    chunk_index=chunk_index,
                    audio_format=AudioFormat.PCM_16KHZ_MONO,
                    sample_rate_hz=self._sample_rate_hz,
                    channel_count=1,
                    duration_seconds=chunk_duration,
                    provider_name=self.provider_name,
                    model_name=request.model_name or self.default_model,
                    speaker_id=request.speaker_id or self._default_speaker_id,
                    is_final=True,
                    finish_reason="complete",
                    request_id=request.request_id,
                    timing=timing,
                    interruption=request.interruption,
                )

        except PipelineCancelledError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Piper synthesis error: {exc}") from exc
        finally:
            # Cleanup process
            if process.returncode is None:
                process.kill()
                try:
                    await asyncio.wait_for(process.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    pass

    async def aclose(self) -> None:
        """No persistent resources to close for subprocess-based provider."""
        pass
