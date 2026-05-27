"""Whisper.cpp-backed streaming STT provider.

Why this file exists
- Bridge the realtime transcription orchestrator to the existing Whisper.cpp
  infrastructure using a window-oriented decode adapter.

Orchestration responsibility
- Materialize the current rolling window as a temporary WAV file, decode it,
  and return a transcript hypothesis that the stabilizer can process.

Realtime implications
- Uses async offloading so the event loop is not blocked by the Whisper call.
- Temp-file materialization keeps the provider decoupled from audio hardware.

Stability tradeoffs
- The provider returns the best transcript it can from the current window;
  stabilization remains the job of the orchestration layer.

Cancellation behavior
- Checks cancellation before decode starts and after decode completes.
  Existing Whisper subprocess work remains bounded by the service timeout.

Latency implications
- Longer windows improve accuracy but increase decode time and perceived lag.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Callable, Optional
from uuid import uuid4

from app.core.config import AppSettings, get_settings
from app.core.logger import get_logger
from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError
from app.voice.stt_service import WhisperCppSTTService
from app.core.exceptions import ExternalServiceError

from .stt_provider import StreamingSTTProvider, StreamingSTTProviderError
from .transcript_models import TranscriptConfidence, TranscriptHypothesis, TranscriptTiming
from .transcript_window import RollingTranscriptionWindow


class WhisperStreamingProvider(StreamingSTTProvider):
    """Decode rolling windows through the existing Whisper.cpp service."""

    def __init__(
        self,
        *,
        service: WhisperCppSTTService | None = None,
        settings: AppSettings | None = None,
        decode_callable: Callable[[Path], str] | None = None,
        language: str | None = None,
        logger=None,
    ) -> None:
        self.provider_name = "whisper.cpp"
        self._logger = logger or get_logger(self.__class__.__name__)
        self._settings = settings or get_settings()
        self._service = service or WhisperCppSTTService(self._settings, logger=self._logger)
        self._decode_callable = decode_callable
        self._language = language or self._settings.whisper_language

    def _decode_sync(self, wav_path: Path) -> str:
        if self._decode_callable is not None:
            return self._decode_callable(wav_path)
        return self._service.transcribe(wav_path, language=self._language)

    async def decode_window(
        self,
        window: RollingTranscriptionWindow,
        *,
        final: bool = False,
        cancellation_token: CancellationToken | None = None,
    ) -> TranscriptHypothesis:
        if cancellation_token is not None and cancellation_token.is_cancelled:
            raise PipelineCancelledError(cancellation_token.reason or "transcription cancelled")

        if not window.chunk_count:
            now = monotonic_now()
            return TranscriptHypothesis(
                text="",
                is_final=final,
                confidence=TranscriptConfidence(score=0.0, provider_name=self.provider_name, token_count=0),
                timing=TranscriptTiming(now, now, now, now),
                chunk_count=0,
                window_name=window.name,
            )

        wav_path = window.materialize_wav_file(prefix=f"{window.name}_{uuid4().hex}_")
        decode_started_at = monotonic_now()
        try:
            text = await asyncio.to_thread(self._decode_sync, wav_path)
            if cancellation_token is not None and cancellation_token.is_cancelled:
                raise PipelineCancelledError(cancellation_token.reason or "transcription cancelled")
            decode_finished_at = monotonic_now()
            confidence_score = 0.5 if text else 0.0
            return TranscriptHypothesis(
                text=text.strip(),
                is_final=final,
                confidence=TranscriptConfidence(
                    score=confidence_score,
                    provider_name=self.provider_name,
                    token_count=len(text.split()) if text else 0,
                ),
                timing=TranscriptTiming(
                    window_start_seconds=window.window_start_seconds,
                    window_end_seconds=window.window_end_seconds,
                    decode_started_at=decode_started_at,
                    decode_finished_at=decode_finished_at,
                ),
                chunk_count=window.chunk_count,
                window_name=window.name,
                chunk_start_index=window.oldest_sequence_index,
                chunk_end_index=window.newest_sequence_index,
            )
        except PipelineCancelledError:
            raise
        except ExternalServiceError as exc:
            # Treat a missing transcript as a recoverable condition: return
            # an empty hypothesis with low confidence so the orchestration
            # layer can decide how to proceed. This avoids bubbling an
            # external binary quirk into an unhandled request error.
            self._logger.warning("Whisper provider returned no transcript: %s", exc)
            decode_finished_at = monotonic_now()
            return TranscriptHypothesis(
                text="",
                is_final=final,
                confidence=TranscriptConfidence(score=0.0, provider_name=self.provider_name, token_count=0),
                timing=TranscriptTiming(
                    window_start_seconds=window.window_start_seconds,
                    window_end_seconds=window.window_end_seconds,
                    decode_started_at=decode_started_at,
                    decode_finished_at=decode_finished_at,
                ),
                chunk_count=window.chunk_count,
                window_name=window.name,
                chunk_start_index=window.oldest_sequence_index,
                chunk_end_index=window.newest_sequence_index,
            )
        except Exception as exc:
            raise StreamingSTTProviderError(f"Whisper streaming decode failed: {exc}") from exc
        finally:
            try:
                wav_path.unlink(missing_ok=True)
            except Exception:
                pass

    async def aclose(self) -> None:
        return None
