"""Synthesis streaming primitives for the realtime voice runtime."""

from .interruption_controller import InterruptionController, InterruptionState
from .playback_coordinator import PlaybackCoordinator, PlaybackDecision, PlaybackStateSnapshot
from .playback_queue import PlaybackQueue, PlaybackQueueMetrics
from .piper_streaming_provider import PiperStreamingProvider
from .speech_scheduler import SpeechScheduler, SpeechSchedulerConfig
from .speech_synthesizer import SpeechSynthesizer, SpeechSynthesizerConfig
from .synthesis_models import (
    AudioFormat,
    PlaybackEvent,
    PlaybackMetadata,
    SynthesisRequest,
    SynthesisStreamItem,
    SynthesisStrategy,
    SynthesisTiming,
    SynthesizedAudioChunk,
)
from .tts_provider import StreamingTTSProvider, SynthesisProviderError

__all__ = [
    "AudioFormat",
    "InterruptionController",
    "InterruptionState",
    "PiperStreamingProvider",
    "PlaybackCoordinator",
    "PlaybackDecision",
    "PlaybackEvent",
    "PlaybackMetadata",
    "PlaybackQueue",
    "PlaybackQueueMetrics",
    "PlaybackStateSnapshot",
    "SpeechScheduler",
    "SpeechSchedulerConfig",
    "SpeechSynthesizer",
    "SpeechSynthesizerConfig",
    "SynthesisProviderError",
    "SynthesisRequest",
    "SynthesisStreamItem",
    "SynthesisStrategy",
    "SynthesisTiming",
    "SynthesizedAudioChunk",
    "StreamingTTSProvider",
]