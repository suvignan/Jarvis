"""Health endpoint for readiness checks."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter

from app.schemas.voice_schema import HealthResponse


router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
	# This endpoint is intentionally simple so infrastructure and monitoring can
	# tell if the backend process is alive without touching the voice pipeline.
	return HealthResponse(
		status="ok",
		service="jarvis-backend",
		version="0.1.0",
		timestamp=datetime.now(tz=UTC),
	)
