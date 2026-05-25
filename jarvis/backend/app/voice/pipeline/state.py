"""Pipeline lifecycle state models.

This module gives the realtime voice runtime a shared vocabulary for start,
run, drain, interrupt, stop, and failure states. Keeping these enums separate
from the queue and event models makes the orchestration layer easier to reason
about and easier to observe.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum


def _utc_now() -> datetime:
	return datetime.now(tz=UTC)


class PipelineState(str, Enum):
	"""High-level lifecycle states for a voice pipeline."""

	IDLE = "idle"
	STARTING = "starting"
	RUNNING = "running"
	DRAINING = "draining"
	INTERRUPTED = "interrupted"
	STOPPING = "stopping"
	STOPPED = "stopped"
	FAILED = "failed"


class PipelineShutdownReason(str, Enum):
	"""Common reasons a pipeline can stop."""

	COMPLETED = "completed"
	CANCELLED = "cancelled"
	INTERRUPTED = "interrupted"
	FAILED = "failed"
	SHUTDOWN = "shutdown"


@dataclass(slots=True, kw_only=True)
class PipelineStateSnapshot:
	"""Point-in-time state for a pipeline instance."""

	pipeline_id: str
	state: PipelineState = PipelineState.IDLE
	started_at: datetime | None = None
	updated_at: datetime = field(default_factory=_utc_now)
	stopped_at: datetime | None = None
	active_stage: str | None = None
	reason: str | None = None
	trace_id: str | None = None
	transition_count: int = 0


@dataclass(slots=True, kw_only=True)
class PipelineTransition:
	"""A single state change that can be logged or observed."""

	pipeline_id: str
	from_state: PipelineState
	to_state: PipelineState
	changed_at: datetime = field(default_factory=_utc_now)
	reason: PipelineShutdownReason | None = None
	trace_id: str | None = None
	active_stage: str | None = None
