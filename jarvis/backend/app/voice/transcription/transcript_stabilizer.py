"""Simple transcript stabilization for noisy partial results.

Why this file exists
- Prevent the streaming STT layer from emitting every intermediate hypothesis
  as if it were stable.

Orchestration responsibility
- Compare consecutive hypotheses, track stable prefixes, and emit revision
 metadata plus partial/final transcript events.

Realtime implications
- Stabilization slightly delays visibility of changes, but improves the
  readability of partial output.

Stability tradeoffs
- We favor a conservative stable-prefix rule to avoid noisy churn.

Cancellation behavior
- Stabilization is purely in-memory and does not block on external I/O.

Latency implications
- The algorithm is linear in token count and intentionally lightweight.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.voice.buffering.timing import monotonic_now

from .transcript_models import (
    FinalTranscriptEvent,
    PartialTranscriptEvent,
    TranscriptHypothesis,
    TranscriptRevision,
    TranscriptStreamItem,
)


def _tokenize(text: str) -> list[str]:
    return [token for token in text.strip().split() if token]


def _common_prefix(left: list[str], right: list[str]) -> list[str]:
    prefix: list[str] = []
    for left_token, right_token in zip(left, right):
        if left_token != right_token:
            break
        prefix.append(left_token)
    return prefix


@dataclass(slots=True)
class TranscriptStabilizationState:
    previous_text: str = ""
    stable_prefix: str = ""
    revision_count: int = 0
    partial_count: int = 0
    final_count: int = 0


class TranscriptStabilizer:
    """Turn unstable hypotheses into cleaner partial and final events."""

    def __init__(self, *, name: str = "transcript_stabilizer") -> None:
        self._name = name
        self._state = TranscriptStabilizationState()

    @property
    def name(self) -> str:
        return self._name

    @property
    def revision_count(self) -> int:
        return self._state.revision_count

    @property
    def stable_prefix(self) -> str:
        return self._state.stable_prefix

    def reset(self) -> None:
        self._state = TranscriptStabilizationState()

    def stabilize(self, hypothesis: TranscriptHypothesis) -> list[TranscriptStreamItem]:
        current_text = hypothesis.text.strip()
        previous_tokens = _tokenize(self._state.previous_text)
        current_tokens = _tokenize(current_text)
        stable_tokens = _common_prefix(previous_tokens, current_tokens)

        if hypothesis.is_final:
            stable_tokens = current_tokens

        stable_prefix = " ".join(stable_tokens).strip()
        unstable_suffix = current_text[len(stable_prefix):].lstrip() if current_text.startswith(stable_prefix) else current_text

        revision = TranscriptRevision(
            revision_index=self._state.revision_count + 1,
            previous_text=self._state.previous_text,
            current_text=current_text,
            stable_prefix=stable_prefix,
            unstable_suffix=unstable_suffix,
            is_final=hypothesis.is_final,
            created_at_seconds=monotonic_now(),
            chunk_start_index=hypothesis.chunk_start_index,
            chunk_end_index=hypothesis.chunk_end_index,
        )

        events: list[TranscriptStreamItem] = []
        changed = current_text != self._state.previous_text or hypothesis.is_final

        if changed:
            self._state.revision_count += 1
            self._state.stable_prefix = stable_prefix
            self._state.previous_text = current_text

            partial_event = PartialTranscriptEvent(
                text=current_text,
                stable_prefix=stable_prefix,
                unstable_suffix=unstable_suffix,
                confidence=hypothesis.confidence,
                timing=hypothesis.timing,
                revision=revision,
                chunk_count=hypothesis.chunk_count,
                window_name=hypothesis.window_name,
                emitted_at_seconds=monotonic_now(),
            )
            self._state.partial_count += 1
            events.append(partial_event)

            if hypothesis.is_final:
                final_event = FinalTranscriptEvent(
                    text=current_text,
                    confidence=hypothesis.confidence,
                    timing=hypothesis.timing,
                    revision=revision,
                    chunk_count=hypothesis.chunk_count,
                    window_name=hypothesis.window_name,
                    emitted_at_seconds=monotonic_now(),
                )
                self._state.final_count += 1
                events.append(final_event)

        return events
