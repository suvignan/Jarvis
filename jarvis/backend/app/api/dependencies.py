"""Dependency helpers keep route handlers free of construction logic.

The routes should only request the services they need. App state owns the
singletons, and these helpers provide the narrow access layer FastAPI expects.
"""

from __future__ import annotations

import logging

from fastapi import Request

from app.core.config import AppSettings, get_settings
from app.services.assistant_service import AssistantService


def get_app_settings() -> AppSettings:
	return get_settings()


def get_app_logger(request: Request) -> logging.Logger:
	return request.app.state.logger


def get_assistant_service(request: Request) -> AssistantService:
	return request.app.state.assistant_service
