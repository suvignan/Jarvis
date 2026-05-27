"""Voice pipeline API routes.

The route layer is intentionally thin: it validates the request body, hands the
work to the assistant service, and returns a typed response. That keeps HTTP
concerns out of the core pipeline logic.
"""

from __future__ import annotations

import json
import time
import uuid
from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_assistant_service
from app.api.middleware import get_request_id, get_contextual_logger
from app.services.assistant_service import AssistantService

logger = get_contextual_logger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"])


@router.post("/turn")
async def process_voice_turn(
	request: Request,
	assistant_service: AssistantService = Depends(get_assistant_service),
):
	# PATCH: Bypass Pydantic validation which hangs for ~58 seconds
	# Parse JSON manually instead

	request_id = get_request_id() or f"req-{uuid.uuid4().hex[:12]}"
	
	try:
		# Read the full body now that the BaseHTTPMiddleware has been removed.
		body_bytes = await request.body()
		body = json.loads(body_bytes.decode("utf-8"))
		capture_seconds = float(body.get("capture_seconds", 5.0))
		playback = bool(body.get("playback", True))
		language = body.get("language", None)
		audio_data = body.get("audio_data", None)
	except Exception as exc:
		logger.error(f"[VOICE_ROUTE] parse failed: {type(exc).__name__}: {exc}", extra={"request_id": request_id})
		return {"error": f"Body parse error: {str(exc)}"}, 400
	
	logger.info("[VOICE_ROUTE_ENTRY] processing", extra={"request_id": request_id})
	
	logger.info(f"[VOICE_ROUTE] started capture_seconds={capture_seconds} has_audio={audio_data is not None}", extra={"request_id": request_id})
	
	try:
		logger.info("[VOICE_ROUTE] calling service", extra={"request_id": request_id})
		result = await assistant_service.process_voice_turn(
			capture_seconds=capture_seconds,
			playback=playback,
			language=language,
			audio_data=audio_data,
		)
		logger.info(f"[VOICE_ROUTE] service returned", extra={"request_id": request_id})
		logger.info(
			f"[VOICE_ROUTE] turn completed transcript_len={len(result.transcript)} response_len={len(result.response_text)}",
			extra={"request_id": request_id},
		)
		# Attach timing metrics if present; measure response send time
		send_start = time.time()
		response_data = {
			"transcript": result.transcript,
			"response_text": result.response_text,
			"audio_path": str(result.speech_path) if result.speech_path else None,
			"playback_completed": result.playback_completed,
			"timings": result.timings or {},
		}
		# response send overhead
		response_send_ms = (time.time() - send_start) * 1000
		response_data["timings"]["response_send_ms"] = response_send_ms
		return response_data
	except Exception as exc:
		logger.error(
			f"[VOICE_ROUTE] turn failed: {type(exc).__name__}: {str(exc)}",
			extra={"request_id": request_id},
		)
		raise
