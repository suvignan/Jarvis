"""Small bootstrap helper to expose a default observability sink for local dev.

This file provides `get_default_sink()` and `set_default_sink()` so new
components can opt into in-process observability without touching global
application bootstrap code. Keep lightweight and optional.
"""
from __future__ import annotations

from typing import Optional

try:
    from app.voice.observability.local_sink import InProcessObservability
except Exception:
    InProcessObservability = None  # type: ignore

_DEFAULT_SINK = None


def get_default_sink():
    global _DEFAULT_SINK
    if _DEFAULT_SINK is None and InProcessObservability is not None:
        _DEFAULT_SINK = InProcessObservability()
    return _DEFAULT_SINK


def set_default_sink(sink) -> None:
    global _DEFAULT_SINK
    _DEFAULT_SINK = sink
