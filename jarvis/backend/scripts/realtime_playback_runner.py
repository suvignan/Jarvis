"""End-to-end synthesis -> playback diagnostics harness.

This script wires the SpeechSynthesizer to the OutputCoordinator and
plays synthesized PCM to the local device (or a noop provider). It is
intended for Phase 3B.6 validation of interruption, timing, and lifecycle.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.logger import configure_logging, get_logger
from app.voice.coordination.primitives import TaskCoordinator
from app.voice.coordination.scope import PipelineScope
from app.voice.observability.bootstrap import get_default_sink
from app.voice.synthesis.speech_synthesizer import SpeechSynthesizer
from app.voice.synthesis.piper_streaming_provider import PiperStreamingProvider
from app.voice.synthesis.synthesis_models import FinalizedResponseChunk
from app.voice.synthesis.interruption_controller import InterruptionController
from app.voice.audio_output.device_manager import DeviceManager
from app.voice.audio_output.output_coordinator import OutputCoordinator
from app.voice.audio_output.interruption_bridge import InterruptionBridge


@dataclass
class Args:
    text: str
    piper_executable: str | None
    model_path: str | None
    use_noop: bool = False
    interrupt_after: float | None = None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Realtime playback harness: synthesize text and play to device.")
    p.add_argument("--text", type=str, required=True, help="Text to synthesize and play.")
    p.add_argument("--piper-exe", type=str, help="Path to piper executable.")
    p.add_argument("--model", type=str, help="Path to piper model directory/file.")
    p.add_argument("--noop", action="store_true", dest="use_noop", help="Use noop audio provider instead of real device.")
    p.add_argument("--interrupt-after", type=float, help="If set, signal interruption after N seconds.")
    return p


async def run(args: Args) -> int:
    logger = get_logger("realtime_playback_runner")
    sink = get_default_sink()

    coordinator = TaskCoordinator()
    coordinator.set_observability(sink)
    scope = PipelineScope(coordinator=coordinator, observability=sink, name="playback_harness")
    interruption_controller = InterruptionController()

    class DummyTTS:
        provider_name = "dummy"
        default_model = "dummy"
        default_speaker_id = 0

        async def synthesize_streaming(self, request, *, cancellation_token=None):
            from app.voice.buffering.timing import monotonic_now
            from app.voice.synthesis.synthesis_models import AudioFormat, SynthesizedAudioChunk, SynthesisTiming

            samples = int(0.25 * 16000)
            chunk_bytes = b"\x00\x00" * samples

            timing = SynthesisTiming(
                synthesis_started_at=monotonic_now(),
                first_chunk_at=monotonic_now(),
                last_chunk_at=monotonic_now(),
                chunk_count=1,
                audio_samples_count=samples,
                audio_duration_seconds=0.25,
            )
            yield SynthesizedAudioChunk(
                audio_bytes=chunk_bytes,
                chunk_index=0,
                audio_format=AudioFormat.PCM_16KHZ_MONO,
                sample_rate_hz=16000,
                channel_count=1,
                duration_seconds=0.25,
                provider_name=self.provider_name,
                model_name=self.default_model,
                speaker_id=self.default_speaker_id,
                is_final=False,
                timing=timing,
            )
            await asyncio.sleep(0.05)
            yield SynthesizedAudioChunk(
                audio_bytes=chunk_bytes,
                chunk_index=1,
                audio_format=AudioFormat.PCM_16KHZ_MONO,
                sample_rate_hz=16000,
                channel_count=1,
                duration_seconds=0.25,
                provider_name=self.provider_name,
                model_name=self.default_model,
                speaker_id=self.default_speaker_id,
                is_final=True,
                finish_reason="complete",
                timing=SynthesisTiming(
                    synthesis_started_at=timing.synthesis_started_at,
                    first_chunk_at=timing.first_chunk_at,
                    last_chunk_at=monotonic_now(),
                    completed_at=monotonic_now(),
                    chunk_count=2,
                    audio_samples_count=samples,
                    audio_duration_seconds=0.25,
                ),
            )

        async def aclose(self) -> None:
            return None

    # Build provider
    device_mgr = DeviceManager()
    if args.use_noop or not args.piper_executable or not args.model_path:
        logger.info("No Piper provider configured; using noop synthesis path")
        provider = DummyTTS()
    else:
        provider = PiperStreamingProvider(args.piper_executable, args.model_path)

    synthesizer = SpeechSynthesizer(provider=provider, observability_sink=sink)

    # Register resources so PipelineScope shuts them down deterministically
    scope.register(synthesizer, name="speech_synthesizer")
    scope.register(device_mgr, name="device_manager")
    scope.register(synthesizer.playback_queue, name="playback_queue")
    scope.register(interruption_controller, name="interruption_controller")

    # Build coordinator and bridge
    output_coord = OutputCoordinator(device_mgr, synthesizer.playback_queue, interruption_controller, task_coordinator=coordinator)
    bridge = InterruptionBridge(interruption_controller, output_coord)

    scope.register(output_coord, name="output_coordinator")
    scope.register(bridge, name="interruption_bridge")

    # Start coordinator and bridge under the PipelineScope's coordinator
    await output_coord.start()
    await bridge.start(task_coordinator=coordinator)

    # Build a FinalizedResponseChunk for the text
    chunk = FinalizedResponseChunk(
        text=args.text,
        chunk_index=0,
        token_count=len(args.text.split()),
        boundary_reason="manual",
        provider_name=getattr(provider, "provider_name", "piper"),
        model_name=getattr(provider, "default_model", None) if provider is not None else None,
    )

    # Optionally schedule interruption
    async def interrupt_later() -> None:
        if args.interrupt_after is None:
            return
        await asyncio.sleep(args.interrupt_after)
        logger.info("Triggering interruption after %s seconds", args.interrupt_after)
        interruption_controller.signal_interruption("user_request", source="harness")

    # Synthesize and await completion
    try:
        if args.interrupt_after is not None:
            scope.create_task(interrupt_later(), name="interrupt_timer")

        # Drive synthesis directly; the provider emits chunks, the synthesizer enqueues them,
        # and the output coordinator consumes them in order.
        async for _ in synthesizer.synthesize_from_chunk(chunk, cancellation_token=interruption_controller.cancellation_token):
            await asyncio.sleep(0)  # noop to allow loop progression

        # Allow a brief time for playback to finish
        await asyncio.sleep(1.0)

    finally:
        await scope.shutdown(reason="harness_complete", timeout_seconds=5.0)

    return 0


def main() -> int:
    configure_logging()
    parser = build_parser()
    ns = parser.parse_args()
    args = Args(text=ns.text, piper_executable=ns.piper_exe, model_path=ns.model, use_noop=ns.use_noop, interrupt_after=ns.interrupt_after)
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
