"""Run one real microphone conversational turn through the live runtime."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
	sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.config import AISettings
from app.ai.context.context_manager import ConversationContextManager
from app.ai.observability.ai_observability import AIObservability
from app.ai.orchestration.ai_orchestrator import AIOrchestrationService
from app.ai.parsers.response_parser import ResponseParser
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.prompts.prompt_manager import PromptManager
from app.ai.streaming.stream_handler import StreamHandler
from app.core.config import get_settings
from app.core.logger import configure_logging, get_logger
from app.voice.live_conversation_runtime import LiveConversationRuntime
from app.voice.stt_service import WhisperCppSTTService


def _build_ai_service(ai_settings: AISettings):
	logger = get_logger("realtime_conversation_runner.ai")
	provider = OllamaProvider(ai_settings, logger)
	prompt_manager = PromptManager(ai_settings, logger)
	response_parser = ResponseParser(logger)
	context_manager = ConversationContextManager(max_messages=ai_settings.max_context_messages, logger=logger)
	stream_handler = StreamHandler(logger)
	observability = AIObservability(logger)
	return AIOrchestrationService(
		settings=ai_settings,
		provider=provider,
		prompt_manager=prompt_manager,
		response_parser=response_parser,
		stream_handler=stream_handler,
		observability=observability,
		context_manager=context_manager,
		logger=logger,
	)


async def _run(capture_seconds: float, playback: bool, language: str | None) -> int:
	settings = get_settings()
	ai_settings = AISettings.from_app_settings(settings)
	configure_logging(settings)
	logger = get_logger("realtime_conversation_runner")

	stt = WhisperCppSTTService(settings, logger)
	ai_service = _build_ai_service(ai_settings)
	runtime = LiveConversationRuntime(settings, stt, ai_service, logger=logger)

	await runtime.start()
	try:
		transcript, response_text, _speech_path, playback_completed, mic_path = await runtime.process_turn(
			capture_seconds=capture_seconds,
			language=language,
			playback=playback,
		)
		print("live conversation validation complete")
		print(f"microphone_path={mic_path}")
		print(f"transcript={transcript}")
		print(f"response_text={response_text}")
		print(f"playback_completed={playback_completed}")
		return 0
	finally:
		await runtime.aclose()


def main() -> int:
	parser = argparse.ArgumentParser(description="Run one realtime conversational turn using live microphone capture.")
	parser.add_argument("--capture-seconds", type=float, default=8.0)
	parser.add_argument("--no-playback", action="store_true")
	parser.add_argument("--language", type=str, default=None)
	args = parser.parse_args()
	return asyncio.run(_run(capture_seconds=args.capture_seconds, playback=not args.no_playback, language=args.language))


if __name__ == "__main__":
	raise SystemExit(main())