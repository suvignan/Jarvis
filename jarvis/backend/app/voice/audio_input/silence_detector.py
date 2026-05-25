"""Silence and voice-activity helpers for live microphone input."""

from __future__ import annotations

from array import array
from dataclasses import dataclass

from app.voice.buffering.chunk_models import RawAudioChunk


@dataclass(slots=True)
class AudioSilenceObservation:
	amplitude: float
	is_silent: bool
	duration_seconds: float


@dataclass(slots=True)
class SilenceDetector:
	"""Very small amplitude-based silence detector.

	The detector intentionally stays simple: the input pipeline only needs a
	bounded voice-activity signal, not a full VAD model.
	"""

	threshold: float = 0.02

	def measure(self, chunk: RawAudioChunk) -> AudioSilenceObservation:
		amplitude = self._normalized_peak(chunk.samples)
		return AudioSilenceObservation(
			amplitude=amplitude,
			is_silent=amplitude < self.threshold,
			duration_seconds=chunk.duration,
		)

	def is_silent(self, chunk: RawAudioChunk) -> bool:
		return self.measure(chunk).is_silent

	def _normalized_peak(self, samples: bytes) -> float:
		if not samples:
			return 0.0
		pcm = array("h")
		pcm.frombytes(samples)
		if not pcm:
			return 0.0
		peak = max(abs(sample) for sample in pcm)
		return min(1.0, peak / 32768.0)
