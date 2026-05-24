"""Compatibility timing helpers.

This module keeps a stable import path for timing utilities while delegating
implementation to latency_tracker. It avoids duplicated timing logic.
"""

from app.utils.latency_tracker import (  # noqa: F401
    LatencyTracker,
    LatencyBudget,
    OperationLatency,
    RequestLatencies,
    latency_tracked,
    track_latency,
    track_latency_async,
)
