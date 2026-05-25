"""Audio output layer for realtime playback (Phase 3B.6).

This package provides a small, platform-agnostic abstraction for
playing PCM audio to real speaker hardware with interruption-safe
semantics and observability hooks.
"""

from .output_provider import AudioOutputProvider, NoopAudioOutputProvider
from .pcm_player import PCMPlayer
from .device_manager import DeviceManager
from .output_coordinator import OutputCoordinator
from .interruption_bridge import InterruptionBridge
from .playback_metrics import PlaybackMetrics

__all__ = [
    "AudioOutputProvider",
    "NoopAudioOutputProvider",
    "PCMPlayer",
    "DeviceManager",
    "OutputCoordinator",
    "InterruptionBridge",
    "PlaybackMetrics",
]
