"""FastAPI application entrypoint for Jarvis.

The app object should stay lightweight and declarative. It wires middleware,
lifespan hooks, routes, and app-scoped services, while the actual voice work
stays inside the orchestration and infrastructure layers.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.llm_service import OllamaLLMService
from app.api.routes import health_router, voice_router
from app.core.config import get_settings
from app.core.exceptions import ConfigurationError, ExternalServiceError, JarvisError, VoicePipelineError
from app.core.logger import configure_logging, get_logger
from app.services.assistant_service import AssistantService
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
	app_logger = get_logger("jarvis.app")

	audio_manager = AudioManager(settings, app_logger)
	llm_service = OllamaLLMService(settings, app_logger)
	stt_service = WhisperCppSTTService(settings, app_logger)
	tts_service = PiperTTSService(settings, app_logger)
	assistant_service = AssistantService(
		settings=settings,
		audio_manager=audio_manager,
		stt_service=stt_service,
		llm_service=llm_service,
		tts_service=tts_service,
		logger=app_logger,
	)

	app.state.settings = settings
	app.state.logger = app_logger
	app.state.audio_manager = audio_manager
	app.state.llm_service = llm_service
	app.state.stt_service = stt_service
	app.state.tts_service = tts_service
	app.state.assistant_service = assistant_service

	# Logging startup here makes boot failures visible even before the first HTTP
	# request hits the app.
	app_logger.info("Jarvis backend starting", extra={"app_version": settings.app_version})
	try:
		yield
	finally:
		assistant_service.close()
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


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
	# Middleware is the cleanest place for request timing because it wraps every
	# route without duplicating code in handlers.
	logger = getattr(request.app.state, "logger", logging.getLogger("jarvis.http"))
	started_at = time.perf_counter()
	try:
		response = await call_next(request)
	except Exception:
		logger.exception("Unhandled request error", extra={"path": request.url.path, "method": request.method})
		raise

	elapsed_ms = (time.perf_counter() - started_at) * 1000
	logger.info(
		"HTTP request completed",
		extra={
			"method": request.method,
			"path": request.url.path,
			"status_code": response.status_code,
			"duration_ms": round(elapsed_ms, 2),
		},
	)
	return response


@app.exception_handler(JarvisError)
async def jarvis_exception_handler(_: Request, exc: JarvisError):
	# Mapping our own exceptions to HTTP responses here keeps the routes and
	# services free from FastAPI-specific error handling.
	status_code = 500 if isinstance(exc, ConfigurationError) else 503
	if isinstance(exc, VoicePipelineError):
		status_code = 503
	if isinstance(exc, ExternalServiceError):
		status_code = 503
	return JSONResponse(status_code=status_code, content={"detail": str(exc)})


app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(voice_router, prefix=settings.api_prefix)
