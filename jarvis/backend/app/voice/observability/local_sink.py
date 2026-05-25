"""In-process observability sink used for local diagnostics and tests.

This sink implements `VoiceObservabilitySink` and records a small set of
observability events in memory. It is intentionally lightweight and
noop-safe for production use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .interfaces import VoiceObservabilitySink, TimingSample


@dataclass
class InProcessObservability(VoiceObservabilitySink):
	"""Collect basic telemetry in memory for diagnostics.

	This is not intended as a production metrics sink; it helps local
	diagnostics and unit tests inspect that observability calls were made.
	"""

	generation_timings: list[dict[str, Any]] = field(default_factory=list)
	latencies: list[TimingSample] = field(default_factory=list)
	queue_depths: list[dict[str, Any]] = field(default_factory=list)
	interruptions: list[dict[str, Any]] = field(default_factory=list)
	buffer_states: list[dict[str, Any]] = field(default_factory=list)

	def record_generation_timing(
		self,
		stage_name: str,
		duration_seconds: float,
		*,
		first_token_latency_seconds: float | None = None,
		chunk_count: int = 0,
		pipeline_id: str | None = None,
	) -> None:
		self.generation_timings.append({
			"stage": stage_name,
			"duration": duration_seconds,
			"first_token_latency": first_token_latency_seconds,
			"chunk_count": chunk_count,
			"pipeline_id": pipeline_id,
		})

	def record_generation_throughput(
		self,
		stage_name: str,
		*,
		tokens_per_second: float | None = None,
		chars_per_second: float | None = None,
		chunk_count: int = 0,
		pipeline_id: str | None = None,
	) -> None:
		# store as a latency sample for inspection
		self.latencies.append(TimingSample(stage_name=stage_name + ".throughput", duration_seconds=(tokens_per_second or 0.0), pipeline_id=pipeline_id))

	def record_sentence_cadence(self, stage_name: str, elapsed_seconds: float, *, chunk_index: int = 0, buffer_size: int = 0, boundary_reason: str = "unknown", pipeline_id: str | None = None) -> None:
		self.latencies.append(TimingSample(stage_name=stage_name + ".cadence", duration_seconds=elapsed_seconds, pipeline_id=pipeline_id))

	def record_stt_decode_latency(self, stage_name: str, decode_latency_seconds: float, *, audio_duration_seconds: float = 0.0, pipeline_id: str | None = None) -> None:
		self.latencies.append(TimingSample(stage_name=stage_name + ".stt_decode", duration_seconds=decode_latency_seconds, pipeline_id=pipeline_id))

	def record_transcription_window(self, stage_name: str, *, window_size: int = 0, buffer_depth: int = 0, transcript_length: int = 0, pipeline_id: str | None = None) -> None:
		self.queue_depths.append({"stage": stage_name, "window_size": window_size, "buffer_depth": buffer_depth, "transcript_length": transcript_length, "pipeline_id": pipeline_id})

	def record_transcription_throughput(self, stage_name: str, chars_per_second: float, *, pipeline_id: str | None = None) -> None:
		self.latencies.append(TimingSample(stage_name=stage_name + ".stt_throughput", duration_seconds=chars_per_second, pipeline_id=pipeline_id))

	def record_transcript_revision(self, stage_name: str, old_text: str, new_text: str, *, revision_index: int = 0, pipeline_id: str | None = None) -> None:
		# no-op beyond recording a queue depth event
		self.queue_depths.append({"stage": stage_name + ".revision", "revision_index": revision_index, "pipeline_id": pipeline_id})

	def record_partial_transcript_frequency(self, stage_name: str, partial_event_count: int, *, interval_seconds: float = 0.0, pipeline_id: str | None = None) -> None:
		self.latencies.append(TimingSample(stage_name=stage_name + ".partial_freq", duration_seconds=interval_seconds, pipeline_id=pipeline_id))

	def record_latency(self, name: str, duration_seconds: float, *, pipeline_id: str | None = None, stage_name: str | None = None, trace_id: str | None = None) -> None:
		self.latencies.append(TimingSample(stage_name=name if stage_name is None else stage_name, duration_seconds=duration_seconds, pipeline_id=pipeline_id))

	def record_interruption_timing(self, stage_name: str, elapsed_seconds: float, *, reason: str | None = None, pipeline_id: str | None = None) -> None:
		self.interruptions.append({"stage": stage_name, "elapsed": elapsed_seconds, "reason": reason, "pipeline_id": pipeline_id})

	def record_queue_depth(self, queue_name: str, current_size: int, *, maxsize: int = 0, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
		self.queue_depths.append({"queue": queue_name, "size": current_size, "maxsize": maxsize, "pipeline_id": pipeline_id})

	def record_buffer_state(self, buffer_name: str, current_size: int, buffered_duration_seconds: float, *, maxsize: int = 0, max_duration_seconds: float = 0.0, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
		self.buffer_states.append({"buffer": buffer_name, "size": current_size, "buffered_seconds": buffered_duration_seconds, "pipeline_id": pipeline_id})

	def record_dropped_chunks(self, stage_name: str, count: int, *, reason: str | None = None, trace_id: str | None = None, pipeline_id: str | None = None) -> None:
		self.queue_depths.append({"stage": stage_name + ".dropped", "count": count, "reason": reason, "pipeline_id": pipeline_id})

	def record_overflow_event(self, stage_name: str, overflow_policy: str, *, queue_size: int = 0, queue_maxsize: int = 0, trace_id: str | None = None, pipeline_id: str | None = None, metadata: dict[str, Any] | None = None) -> None:
		self.queue_depths.append({"stage": stage_name + ".overflow", "policy": overflow_policy, "queue_size": queue_size, "queue_maxsize": queue_maxsize, "metadata": metadata, "pipeline_id": pipeline_id})

	# Optional convenience
	def clear(self) -> None:
		self.generation_timings.clear()
		self.latencies.clear()
		self.queue_depths.clear()
		self.interruptions.clear()
		self.buffer_states.clear()

