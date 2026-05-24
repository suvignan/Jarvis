"""Health endpoint for readiness checks."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter

from app.core.health_manager import get_health_manager


router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict:
	# This endpoint now reports both overall status and per-service health so
	# operators can quickly identify which dependency is causing degradation.
	health = get_health_manager().to_dict()
	health["service"] = "jarvis-backend"
	health["version"] = "0.1.0"
	health["timestamp"] = datetime.now(tz=UTC).isoformat()
	return health
