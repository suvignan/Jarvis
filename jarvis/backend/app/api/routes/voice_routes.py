"""Voice pipeline API routes.

The route layer is intentionally thin: it validates the request body, hands the
work to the assistant service, and returns a typed response. That keeps HTTP
concerns out of the core pipeline logic.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.dependencies import get_assistant_service
from app.schemas.voice_schema import VoiceTurnRequest, VoiceTurnResponse
from app.services.assistant_service import AssistantService


router = APIRouter(prefix="/voice", tags=["voice"])


@router.post("/turn", response_model=VoiceTurnResponse)
async def process_voice_turn(
	request: VoiceTurnRequest,
	assistant_service: AssistantService = Depends(get_assistant_service),
) -> VoiceTurnResponse:
	# The route stays thin on purpose: validation happens in the schema, the
	# pipeline lives in the service, and HTTP only connects the two.
	result = await assistant_service.process_voice_turn(
		capture_seconds=request.capture_seconds,
		playback=request.playback,
		language=request.language,
	)
	return VoiceTurnResponse(
		transcript=result.transcript,
		response_text=result.response_text,
		audio_path=str(result.speech_path) if result.speech_path else None,
		playback_completed=result.playback_completed,
	)
