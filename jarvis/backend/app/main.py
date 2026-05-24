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
from urllib.error import URLError
from urllib.request import urlopen

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.llm_service import OllamaLLMService
from app.api.middleware import RequestIDMiddleware, get_contextual_logger, get_request_id
from app.api.routes import health_router, voice_router
from app.core.config import get_settings
from app.core.health_manager import get_health_manager, reset_health_manager
from app.core.lifecycle import get_lifecycle_manager, reset_lifecycle_manager
from app.core.paths import get_runtime_paths
from app.core.exceptions import ConfigurationError, ExternalServiceError, JarvisError, VoicePipelineError
from app.core.logger import configure_logging, get_logger
from app.schemas.error_schema import ErrorFactory
from app.services.assistant_service import AssistantService
from app.utils.latency_tracker import LatencyTracker
from app.voice.audio_manager import AudioManager
from app.voice.stt_service import WhisperCppSTTService
from app.voice.tts_service import PiperTTSService


settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
	"""Build and tear down app-scoped services in one place."""

	# Startup is the right place to build singletons because the app should be
	# ready once the server starts accepting requests.
	configure_logging(settings)
	app_logger = get_contextual_logger("jarvis.app")

	reset_health_manager()
	reset_lifecycle_manager()
	health = get_health_manager()
	lifecycle = get_lifecycle_manager()
	runtime_paths = get_runtime_paths()

	services: dict[str, object | None] = {
		"audio": None,
		"llm": None,
		"stt": None,
		"tts": None,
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

	def phase_llm() -> tuple[bool, str]:
		services["llm"] = OllamaLLMService(settings, app_logger)
		try:
			urlopen(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=2.0).read()
			health.set_healthy("ollama", "Ollama reachable")
			return True, "Ollama reachable"
		except URLError:
			health.set_degraded("ollama", "Ollama not reachable at startup")
			return True, "Ollama not reachable (degraded mode)"

	def phase_tts() -> tuple[bool, str]:
		services["tts"] = PiperTTSService(settings, app_logger)
		if not settings.piper_binary_path.exists() or not settings.piper_model_path.exists():
			health.set_degraded("tts", "Piper binary/model not found")
			return True, "TTS not ready (degraded mode)"
		health.set_healthy("tts", "Piper paths validated")
		return True, "TTS initialized"

	def phase_assistant() -> tuple[bool, str]:
		if not services["audio"] or not services["stt"] or not services["llm"] or not services["tts"]:
			return False, "Cannot build assistant service with missing dependencies"
		services["assistant"] = AssistantService(
			settings=settings,
			audio_manager=services["audio"],
			stt_service=services["stt"],
			llm_service=services["llm"],
			tts_service=services["tts"],
			logger=app_logger,
		)
		return True, "Assistant service initialized"

	lifecycle.register_startup_phase("Validate runtime paths", phase_paths)
	lifecycle.register_startup_phase("Initialize audio", phase_audio)
	lifecycle.register_startup_phase("Initialize Whisper STT", phase_stt)
	lifecycle.register_startup_phase("Initialize Ollama LLM", phase_llm)
	lifecycle.register_startup_phase("Initialize Piper TTS", phase_tts)
	lifecycle.register_startup_phase("Initialize assistant service", phase_assistant)

	startup_ok = await lifecycle.run_startup()
	if not startup_ok:
		health.set_degraded("api", "Startup completed with failures")
		app_logger.warning(lifecycle.get_startup_summary())

	app.state.settings = settings
	app.state.logger = app_logger
	app.state.health_manager = health
	app.state.lifecycle_manager = lifecycle
	app.state.runtime_paths = runtime_paths
	app.state.audio_manager = services["audio"]
	app.state.llm_service = services["llm"]
	app.state.stt_service = services["stt"]
	app.state.tts_service = services["tts"]
	app.state.assistant_service = services["assistant"]

	if app.state.assistant_service:
		lifecycle.register_shutdown_handler(app.state.assistant_service.close)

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

app.add_middleware(
	CORSMiddleware,
	allow_origins=settings.cors_allowed_origins,
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
)
app.add_middleware(RequestIDMiddleware)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
	# Middleware is the cleanest place for request timing because it wraps every
	# route without duplicating code in handlers.
	logger = getattr(request.app.state, "logger", get_logger("jarvis.http"))
	request_id = get_request_id() or request.headers.get("x-request-id", f"req-{uuid.uuid4().hex[:12]}")
	LatencyTracker.init_request(request_id)
	started_at = time.perf_counter()
	try:
		response = await call_next(request)
	except Exception:
		health = getattr(request.app.state, "health_manager", None)
		if health:
			health.set_unhealthy("api", "Unhandled request error")
		logger.exception(
			"Unhandled request error",
			extra={"path": request.url.path, "method": request.method, "request_id": request_id},
		)
		LatencyTracker.clear()
		raise

	elapsed_ms = (time.perf_counter() - started_at) * 1000
	logger.info(
		"HTTP request completed",
		extra={
			"request_id": request_id,
			"method": request.method,
			"path": request.url.path,
			"status_code": response.status_code,
			"duration_ms": round(elapsed_ms, 2),
		},
	)
	LatencyTracker.log_summary(logger)
	LatencyTracker.clear()
	return response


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
	else:
		error = ErrorFactory.internal_error(request_id, error_type=exc.__class__.__name__)

	payload = error.to_dict()
	payload["success"] = False
	return JSONResponse(status_code=error.http_status, content=payload)


app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(voice_router, prefix=settings.api_prefix)
