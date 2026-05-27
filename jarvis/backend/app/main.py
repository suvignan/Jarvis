"""FastAPI application entrypoint for Jarvis.

The app object should stay lightweight and declarative. It wires middleware,
lifespan hooks, routes, and app-scoped services, while the actual voice work
stays inside the orchestration and infrastructure layers.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.ai.config import AISettings
from app.ai.context.context_manager import ConversationContextManager
from app.ai.health import AIHealthProbe
from app.ai.observability.ai_observability import AIObservability
from app.ai.orchestration.ai_orchestrator import AIOrchestrationService
from app.ai.parsers.response_parser import ResponseParser
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.prompts.prompt_manager import PromptManager
from app.ai.streaming.stream_handler import StreamHandler
from app.api.middleware import get_contextual_logger, get_request_id, request_id_context
from app.api.routes import health_router, runtime_router, voice_router
from app.core.config import get_settings
from app.core.health_manager import get_health_manager, reset_health_manager
from app.core.lifecycle import get_lifecycle_manager, reset_lifecycle_manager
from app.core.paths import get_runtime_paths
from app.core.runtime_event_hub import reset_runtime_event_hub
from app.core.exceptions import ConfigurationError, ExternalServiceError, JarvisError, VoicePipelineError
from app.core.logger import configure_logging, get_logger
from app.schemas.error_schema import ErrorFactory
from app.services.assistant_service import AssistantService
from app.utils.latency_tracker import LatencyTracker
from app.voice.audio_manager import AudioManager
from app.voice.live_conversation_runtime import LiveConversationRuntime
from app.voice.stt_service import WhisperCppSTTService
from app.voice.tts_service import PiperTTSService


settings = get_settings()
ai_settings = AISettings.from_app_settings(settings)


def _format_latency_metrics(request_id: str, request_started_at: float) -> str:
	tracker = LatencyTracker.current_request_latencies()
	operation_map = {operation.operation_name: operation.duration_ms for operation in tracker.operations} if tracker else {}
	turn_ms = (time.perf_counter() - request_started_at) * 1000
	stt_ms = operation_map.get("stt")
	llm_ms = operation_map.get("ai_orchestration", operation_map.get("ai.stream"))
	tts_ms = operation_map.get("tts")
	playback_ms = operation_map.get("audio_playback")
	audio_capture_ms = operation_map.get("audio_capture")

	def _format_ms(value: float | None) -> str:
		return f"{value:.1f}" if value is not None else "n/a"

	return (
		f"[METRIC] request_id={request_id} turn_ms={turn_ms:.1f} "
		f"audio_capture_ms={_format_ms(audio_capture_ms)} "
		f"stt_ms={_format_ms(stt_ms)} "
		f"llm_ms={_format_ms(llm_ms)} "
		f"tts_ms={_format_ms(tts_ms)} "
		f"playback_ms={_format_ms(playback_ms)}"
	)


@asynccontextmanager
async def lifespan(app: FastAPI):
	"""Build and tear down app-scoped services in one place."""

	# Startup is the right place to build singletons because the app should be
	# ready once the server starts accepting requests.
	configure_logging(settings)
	app_logger = get_contextual_logger("jarvis.app")

	reset_health_manager()
	reset_lifecycle_manager()
	reset_runtime_event_hub()
	health = get_health_manager()
	lifecycle = get_lifecycle_manager()
	runtime_paths = get_runtime_paths()

	services: dict[str, object | None] = {
		"audio": None,
		"ai": None,
		"stt": None,
		"tts": None,
		"live_runtime": None,
		"assistant": None,
	}

	def phase_paths() -> tuple[bool, str]:
		runtime_paths.log_paths()
		if not settings.whisper_binary_path.exists():
			health.set_unhealthy("whisper", f"Binary missing: {settings.whisper_binary_path}")
			return False, "Whisper binary missing"
		if not settings.whisper_model_path.exists():
			health.set_unhealthy("whisper", f"Model missing: {settings.whisper_model_path}")
			return False, "Whisper model missing"
		health.set_healthy("whisper", "Whisper paths validated")
		return True, "Runtime paths validated"

	def phase_audio() -> tuple[bool, str]:
		try:
			services["audio"] = AudioManager(settings, app_logger)
			health.set_healthy("audio", "Audio manager initialized")
			return True, "Audio manager initialized"
		except Exception as exc:  # noqa: BLE001
			health.set_unhealthy("audio", str(exc))
			return False, f"Audio manager failed: {exc}"

	def phase_stt() -> tuple[bool, str]:
		try:
			services["stt"] = WhisperCppSTTService(settings, app_logger)
			health.set_healthy("whisper", "Whisper initialized")
			return True, "Whisper initialized"
		except Exception as exc:  # noqa: BLE001
			health.set_unhealthy("whisper", str(exc))
			return False, f"Whisper init failed: {exc}"

	async def phase_llm() -> tuple[bool, str]:
		provider = OllamaProvider(ai_settings, app_logger)
		prompt_manager = PromptManager(ai_settings, app_logger)
		response_parser = ResponseParser(app_logger)
		context_manager = ConversationContextManager(max_messages=ai_settings.max_context_messages, logger=app_logger)
		stream_handler = StreamHandler(app_logger)
		observability = AIObservability(app_logger)
		services["ai"] = AIOrchestrationService(
			settings=ai_settings,
			provider=provider,
			prompt_manager=prompt_manager,
			response_parser=response_parser,
			stream_handler=stream_handler,
			observability=observability,
			context_manager=context_manager,
			logger=app_logger,
		)
		probe = AIHealthProbe(ai_settings, provider, app_logger)
		try:
			report = await probe.probe()
			if report.status == "healthy":
				health.set_healthy("ollama", report.message, report.latency_ms)
			elif report.status == "degraded":
				health.set_degraded("ollama", report.message, report.latency_ms)
			else:
				health.set_unhealthy("ollama", report.message)
			if report.status == "unhealthy":
				return True, "AI orchestration initialized (health degraded)"
			return True, "AI orchestration initialized"
		except Exception as exc:  # noqa: BLE001
			health.set_degraded("ollama", f"AI health probe failed: {exc}")
			return True, "AI orchestration initialized (probe failed)"

	def phase_tts() -> tuple[bool, str]:
		services["tts"] = PiperTTSService(settings, app_logger)
		if not settings.piper_binary_path.exists() or not settings.piper_model_path.exists():
			health.set_degraded("tts", "Piper binary/model not found")
			return True, "TTS not ready (degraded mode)"
		health.set_healthy("tts", "Piper paths validated")
		return True, "TTS initialized"

	async def phase_live_runtime() -> tuple[bool, str]:
		if not services["stt"] or not services["ai"]:
			return False, "Cannot build live runtime with missing STT/AI dependencies"
		try:
			runtime = LiveConversationRuntime(
				settings,
				services["stt"],
				services["ai"],
				logger=app_logger,
			)
			await runtime.start()
			services["live_runtime"] = runtime
			if not settings.piper_binary_path.exists() or not settings.piper_model_path.exists():
				health.set_degraded("voice_runtime", "Live runtime initialized without playback path (Piper unavailable)")
				return True, "Live runtime initialized (no-playback mode)"
			health.set_healthy("voice_runtime", "Live voice runtime initialized")
			return True, "Live runtime initialized"
		except Exception as exc:  # noqa: BLE001
			health.set_degraded("voice_runtime", f"Live runtime unavailable: {exc}")
			services["live_runtime"] = None
			return True, "Live runtime unavailable (fallback to legacy pipeline)"

	def phase_assistant() -> tuple[bool, str]:
		if not services["audio"] or not services["stt"] or not services["ai"] or not services["tts"]:
			return False, "Cannot build assistant service with missing dependencies"
		services["assistant"] = AssistantService(
			settings=settings,
			audio_manager=services["audio"],
			stt_service=services["stt"],
			ai_orchestration_service=services["ai"],
			tts_service=services["tts"],
			live_runtime=services["live_runtime"],
			logger=app_logger,
		)
		return True, "Assistant service initialized"

	lifecycle.register_startup_phase("Validate runtime paths", phase_paths)
	lifecycle.register_startup_phase("Initialize audio", phase_audio)
	lifecycle.register_startup_phase("Initialize Whisper STT", phase_stt)
	lifecycle.register_startup_phase("Initialize AI orchestration", phase_llm)
	lifecycle.register_startup_phase("Initialize Piper TTS", phase_tts)
	lifecycle.register_startup_phase("Initialize live conversation runtime", phase_live_runtime)
	lifecycle.register_startup_phase("Initialize assistant service", phase_assistant)

	startup_ok = await lifecycle.run_startup()
	if not startup_ok:
		health.set_degraded("api", "Startup completed with failures")
		app_logger.warning(lifecycle.get_startup_summary())

	app.state.settings = settings
	app.state.ai_settings = ai_settings
	app.state.logger = app_logger
	app.state.health_manager = health
	app.state.lifecycle_manager = lifecycle
	app.state.runtime_paths = runtime_paths
	app.state.audio_manager = services["audio"]
	app.state.ai_orchestration_service = services["ai"]
	app.state.stt_service = services["stt"]
	app.state.tts_service = services["tts"]
	app.state.live_runtime = services["live_runtime"]
	app.state.assistant_service = services["assistant"]

	if app.state.assistant_service:
		lifecycle.register_shutdown_handler(app.state.assistant_service.close)
	if app.state.live_runtime:
		lifecycle.register_shutdown_handler(app.state.live_runtime.aclose)

	health.set_healthy("api", "Jarvis backend running")
	app_logger.info("Jarvis backend starting", extra={"app_version": settings.app_version})
	try:
		yield
	finally:
		await lifecycle.run_shutdown()
		app_logger.info("Jarvis backend shut down")


app = FastAPI(
	title=settings.app_name,
	version=settings.app_version,
	debug=settings.debug,
	lifespan=lifespan,
)

runtime_audio_dir = get_runtime_paths().runtime_dir / "audio"
app.mount("/runtime/audio", StaticFiles(directory=str(runtime_audio_dir)), name="runtime-audio")

app.add_middleware(
	CORSMiddleware,
	allow_origins=settings.cors_allowed_origins,
	allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?$",
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
)
@app.exception_handler(JarvisError)
async def jarvis_exception_handler(_: Request, exc: JarvisError):
	# Standardize all failures so clients always get machine-readable diagnostics.
	request_id = get_request_id() or f"req-{uuid.uuid4().hex[:12]}"
	error_text = str(exc)
	lower_error = error_text.lower()

	if "whisper" in lower_error or "transcrib" in lower_error:
		error = ErrorFactory.stt_unavailable(request_id, details=error_text)
	elif "ollama" in lower_error:
		error = ErrorFactory.llm_unavailable(request_id)
	elif "piper" in lower_error or "text-to-speech" in lower_error:
		error = ErrorFactory.tts_unavailable(request_id)
	elif isinstance(exc, ConfigurationError):
		error = ErrorFactory.validation_error(request_id, field="configuration", reason=error_text)
	elif isinstance(exc, (ExternalServiceError, VoicePipelineError)):
		error = ErrorFactory.internal_error(request_id, error_type=exc.__class__.__name__)
		error.http_status = 503
		error.details = error_text
		error.recoverable = True
	else:
		error = ErrorFactory.internal_error(request_id, error_type=exc.__class__.__name__)

	payload = error.to_dict()
	payload["success"] = False
	# Log final error payload before constructing response to prove materialization
	logger = getattr(_.app.state, "logger", get_logger("jarvis.http"))
	logger.error("[ERROR_RESPONSE] request_id=%s payload=%s", request_id, payload, extra={"request_id": request_id})
	# Build JSONResponse and force rendering to avoid lazy/streamed bodies
	response = JSONResponse(status_code=error.http_status, content=payload)
	try:
		response.render(payload)
		response.headers["content-length"] = str(len(getattr(response, "body", b"")))
	except Exception:
		logger.warning("[ERROR_RESPONSE] failed to render exception handler response for request_id=%s", request_id, extra={"request_id": request_id})
	return response


app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(runtime_router, prefix=settings.api_prefix)
app.include_router(voice_router, prefix=settings.api_prefix)
