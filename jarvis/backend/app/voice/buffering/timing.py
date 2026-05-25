"""Timing helpers for realtime audio buffering.

Why this file exists
- Provide monotonic and wall-clock helpers to annotate chunk timing and to
  calculate latencies without being affected by system clock changes.

Realtime responsibility
- Expose small helpers centered on monotonic time and ISO timestamps for
  observability events.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Tuple


def monotonic_now() -> float:
    """Return monotonic time in seconds.

    Use this for latency math and scheduling.
    """

    return time.monotonic()


def utc_iso_now() -> str:
    """Return current UTC time as an ISO8601 string.

    Useful for human-readable observability events.
    """

    return datetime.now(timezone.utc).isoformat()


def schedule_next(when_monotonic: float, interval_seconds: float) -> float:
    """Compute next monotonic wake time given a start and interval."""

    return when_monotonic + interval_seconds
