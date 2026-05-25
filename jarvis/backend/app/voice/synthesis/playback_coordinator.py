"""Playback lifecycle coordination for realtime audio output.

Why this file exists
- Give the speech synthesis pipeline a small, explicit owner for when
  playback should start, how interruptions should stop it, and when
  resources should be cleaned up.

Orchestration responsibility
- Track playback state, coordinate with the playback queue, and maintain
  deterministic ownership of the playback lifecycle.

Audio timing implications
- Coordinator records playback timing (start, stop, interruption) for
  observability and troubleshooting.

Interruption implications
- Interruption state is recorded immediately and stops new playback
  enqueueing without waiting on downstream cleanup.

Playback ordering tradeoffs
- Coordinator enforces single playback session at a time, preventing
  overlapping or interleaved playback.

Latency implications
- Coordinator is lightweight (minimal state machine) and stays close to
  the playback event.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.voice.buffering.timing import monotonic_now

from .synthesis_models import InterruptionMetadata


@dataclass(slots=True)
class PlaybackStateSnapshot:
    """Minimal state of the current playback session."""

    session_id: str | None = None
    conversation_id: str | None = None
    turn_id: str | None = None
    playback_started: bool = False
    audio_started_at: float | None = None
    interrupted: bool = False
    interruption: InterruptionMetadata | None = None
    chunks_queued: int = 0
    chunks_played: int = 0
    chunks_dropped: int = 0
    total_audio_seconds_queued: float = 0.0
    completed_at_seconds: float | None = None
    updated_at_seconds: float = field(default_factory=monotonic_now)


@dataclass(slots=True)
class PlaybackDecision:
    """Result of playback readiness evaluation."""

    should_start_playback: bool
    reason: str
    can_queue_more: bool


class PlaybackCoordinator:
    """Track playback lifecycle and interruption state."""

    def __init__(self, *, name: str = "playback_coordinator") -> None:
        self._name = name
        self._state = PlaybackStateSnapshot()

    @property
    def name(self) -> str:
        return self._name

    @property
    def state(self) -> PlaybackStateSnapshot:
        return self._state

    def reset(self) -> None:
        """Reset for new playback session."""
        self._state = PlaybackStateSnapshot()

    def evaluate(self, audio_chunk_available: bool = True) -> PlaybackDecision:
        """Decide whether playback should proceed."""
        if self._state.interrupted:
            return PlaybackDecision(
                should_start_playback=False,
                reason="interrupted",
                can_queue_more=False,
            )

        if not audio_chunk_available and not self._state.playback_started:
            return PlaybackDecision(
                should_start_playback=False,
                reason="no_audio_available",
                can_queue_more=True,
            )

        should_start = audio_chunk_available and not self._state.playback_started
        reason = "ready" if should_start else "already_playing"
        can_queue = not self._state.interrupted

        return PlaybackDecision(
            should_start_playback=should_start,
            reason=reason,
            can_queue_more=can_queue,
        )

    def begin_playback(
        self,
        session_id: str | None = None,
        conversation_id: str | None = None,
        turn_id: str | None = None,
    ) -> None:
        """Mark the start of playback."""
        self._state.session_id = session_id
        self._state.conversation_id = conversation_id
        self._state.turn_id = turn_id
        self._state.playback_started = True
        self._state.interrupted = False
        self._state.audio_started_at = monotonic_now()
        self._state.updated_at_seconds = monotonic_now()

    def record_chunk_queued(self, chunk_count: int = 1, audio_seconds: float = 0.0) -> None:
        """Track queued audio chunks."""
        self._state.chunks_queued += chunk_count
        self._state.total_audio_seconds_queued += audio_seconds
        self._state.updated_at_seconds = monotonic_now()

    def record_chunk_played(self, chunk_count: int = 1) -> None:
        """Track played chunks."""
        self._state.chunks_played += chunk_count
        self._state.updated_at_seconds = monotonic_now()

    def record_chunk_dropped(self, chunk_count: int = 1, reason: str = "cancelled") -> None:
        """Track dropped chunks (e.g., due to interruption)."""
        self._state.chunks_dropped += chunk_count
        self._state.updated_at_seconds = monotonic_now()

    def mark_interrupted(self, interruption: InterruptionMetadata | None = None) -> None:
        """Mark playback as interrupted."""
        self._state.interrupted = True
        self._state.interruption = interruption
        if interruption is not None:
            interruption.propagated_at_seconds = monotonic_now()
        self._state.updated_at_seconds = monotonic_now()

    def complete_playback(self) -> None:
        """Mark playback as complete."""
        self._state.playback_started = False
        self._state.completed_at_seconds = monotonic_now()
        self._state.updated_at_seconds = monotonic_now()

    def get_session_duration_seconds(self) -> float | None:
        """Get total duration of current playback session."""
        if self._state.audio_started_at is None:
            return None
        end_time = self._state.completed_at_seconds or monotonic_now()
        return max(0.0, end_time - self._state.audio_started_at)
