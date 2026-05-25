"""Overflow strategies and helpers for the rolling audio buffer.

Why this file exists
- Centralize overflow strategies so producers/consumers can choose behavior
  that matches latency vs completeness tradeoffs.

Strategies implemented
- DROP_OLDEST: keep newest audio, favor low latency (discard history)
- DROP_NEWEST: keep oldest audio, favor completeness (discard incoming)
- BLOCK_PRODUCER: backpressure producers until buffer frees (increases
  end-to-end latency but avoids loss)
- GRACEFUL_DEGRADE: prefer best-effort retention; report drops but do
  not block (hybrid fallback)

Realtime tradeoffs summary (high level)
- Drop oldest: best for low-latency streaming (ASR wants recent audio).
- Drop newest: best for ensuring completeness for single utterances.
- Block producer: safest for data integrity, worst for latency under load.
- Graceful degrade: hybrid that attempts to keep the most useful audio.
"""
from __future__ import annotations

from enum import Enum


class OverflowStrategy(str, Enum):
    DROP_OLDEST = "drop_oldest"
    DROP_NEWEST = "drop_newest"
    BLOCK_PRODUCER = "block_producer"
    GRACEFUL_DEGRADE = "graceful_degrade"


__all__ = ["OverflowStrategy"]
