"""Interruption handling for realtime playback.

Why this file exists
- Provide a focused mechanism for immediately stopping synthesis,
  draining queued playback, and propagating cancellation through the
  entire synthesis pipeline.

Orchestration responsibility
- Own the transition from active playback to cancelled state, ensuring
  no stale audio is emitted after interruption.

Audio timing implications
- Records exact timestamps when interruption is detected and when
  playback is stopped for observability and debugging.

Interruption implications
- This is the canonical interruption handler for synthesis. All cancellation
  propagates through this controller.

Playback ordering tradeoffs
- On interruption, ALL queued playback is dropped. No partial playback.

Latency implications
- Interruption response is immediate (<1ms) via cancellation token.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.voice.buffering.timing import monotonic_now
from app.voice.coordination.primitives import CancellationTokenSource

from .synthesis_models import InterruptionMetadata


@dataclass(slots=True)
class InterruptionState:
    """Snapshot of interruption activity."""

    active: bool = False
    reason: str | None = None
    source: str | None = None
    detected_at_seconds: float | None = None
    propagated_to_synthesis_at: float | None = None
    propagated_to_playback_at: float | None = None
    completion_timestamp: float | None = None
    queue_items_dropped: int = 0


class InterruptionController:
    """Manage interruption propagation and cleanup.

    Coordinates the immediate cancellation of:
    - Active synthesis
    - Queued playback items
    - Audio playback
    """

    def __init__(
        self,
        token_source: CancellationTokenSource | None = None,
        *,
        name: str = "interruption_controller",
    ) -> None:
        self._token_source = token_source or CancellationTokenSource()
        self._name = name
        self._state = InterruptionState()

    @property
    def name(self) -> str:
        return self._name

    @property
    def cancellation_token(self):
        return self._token_source.token

    @property
    def is_interrupted(self) -> bool:
        return self._state.active

    @property
    def state(self) -> InterruptionState:
        return self._state

    def reset(self) -> None:
        """Clear interruption state for new turn."""
        self._state = InterruptionState()

    def signal_interruption(
        self,
        reason: str,
        source: str | None = None,
    ) -> InterruptionMetadata:
        """Signal that an interruption has occurred.

        Sets the cancellation token and records timing.
        """
        if self._state.active:
            # Already interrupted, return existing metadata
            return InterruptionMetadata(
                reason=self._state.reason or reason,
                source=self._state.source or source,
                requested_at_seconds=self._state.detected_at_seconds or monotonic_now(),
            )

        self._state.active = True
        self._state.reason = reason
        self._state.source = source
        self._state.detected_at_seconds = monotonic_now()

        # Signal cancellation token
        self._token_source.cancel(reason=reason)

        return InterruptionMetadata(
            reason=reason,
            source=source,
            requested_at_seconds=self._state.detected_at_seconds,
        )

    def record_synthesis_cancelled(self) -> None:
        """Record that synthesis was cancelled in response to interruption."""
        if self._state.active:
            self._state.propagated_to_synthesis_at = monotonic_now()

    def record_playback_cancelled(self, items_dropped: int = 0) -> None:
        """Record that queued playback was cancelled."""
        if self._state.active:
            self._state.propagated_to_playback_at = monotonic_now()
            self._state.queue_items_dropped = items_dropped

    def record_completion(self) -> None:
        """Record when interruption cleanup is complete."""
        if self._state.active:
            self._state.completion_timestamp = monotonic_now()

    def interrupt_latency_seconds(self) -> float | None:
        """Time from detection to synthesis cancellation."""
        if (self._state.detected_at_seconds is None or 
            self._state.propagated_to_synthesis_at is None):
            return None
        return max(0.0, self._state.propagated_to_synthesis_at - self._state.detected_at_seconds)

    def cleanup_latency_seconds(self) -> float | None:
        """Time from detection to complete cleanup."""
        if (self._state.detected_at_seconds is None or 
            self._state.completion_timestamp is None):
            return None
        return max(0.0, self._state.completion_timestamp - self._state.detected_at_seconds)
