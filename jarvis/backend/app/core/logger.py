"""Central logging setup for the Jarvis backend.

This file exists so every module can get consistent file and console logging
without reconfiguring handlers in scattered places. That keeps the startup path
predictable and avoids duplicate log lines when the app reloads.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from typing import Any

from app.core.config import AppSettings, get_settings


class JsonFormatter(logging.Formatter):
	"""Small structured formatter for file logs."""

	def format(self, record: logging.LogRecord) -> str:
		payload = {
			"timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
			"level": record.levelname,
			"logger": record.name,
			"message": record.getMessage(),
			"module": record.module,
			"function": record.funcName,
			"line": record.lineno,
		}
		if record.exc_info:
			payload["exception"] = self.formatException(record.exc_info)
		return json.dumps(payload, ensure_ascii=True)


def configure_logging(settings: AppSettings | None = None) -> None:
	"""Configure root logging once for the whole application."""

	resolved_settings = settings or get_settings()
	resolved_settings.logs_dir.mkdir(parents=True, exist_ok=True)

	# The root logger is configured once so every module gets the same formatting
	# and file output without building its own logging stack.
	root_logger = logging.getLogger()
	root_logger.setLevel(resolved_settings.log_level.upper())
	root_logger.handlers.clear()

	# Human-readable console logs help during development, while JSON file logs
	# are better for later searching and automated analysis.
	console_handler = logging.StreamHandler()
	console_handler.setLevel(resolved_settings.log_level.upper())
	console_handler.setFormatter(
		logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
	)

	file_handler = RotatingFileHandler(
		filename=str(resolved_settings.log_file_path),
		maxBytes=2_000_000,
		backupCount=3,
		encoding="utf-8",
	)
	file_handler.setLevel(resolved_settings.log_level.upper())
	file_handler.setFormatter(JsonFormatter())

	root_logger.addHandler(console_handler)
	root_logger.addHandler(file_handler)
	# Warnings from libraries should flow into the same log stream so they are
	# not silently lost outside the main application logs.
	logging.captureWarnings(True)


def get_logger(name: str) -> logging.Logger:
	"""Return a standard logger after the root logger has been configured."""

	return logging.getLogger(name)


def get_context_logger(name: str, **context: Any) -> logging.LoggerAdapter:
	"""Return a logger adapter when a caller wants stable contextual fields."""

	return logging.LoggerAdapter(get_logger(name), context)
