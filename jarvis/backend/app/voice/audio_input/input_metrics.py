"""Lightweight metrics for live microphone input."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class InputMetrics:
	captured_chunks: int = 0
	speech_chunks: int = 0
	silence_chunks: int = 0
	turns_started: int = 0
	turns_ready: int = 0
	interruption_requests: int = 0
	dropped_chunks: int = 0
	peak_queue_depth: int = 0
	peak_buffer_duration_seconds: float = 0.0
	last_amplitude: float = 0.0

	def observe_queue_depth(self, depth: int) -> None:
		self.peak_queue_depth = max(self.peak_queue_depth, depth)

	def observe_buffer_duration(self, duration_seconds: float) -> None:
		self.peak_buffer_duration_seconds = max(self.peak_buffer_duration_seconds, duration_seconds)
