"""Centralized configuration for the Jarvis backend.

Keeping settings in one place prevents hard-coded paths and model names from
spreading across the codebase. That matters for a local AI assistant because
model binaries, audio directories, and service URLs usually change per machine.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field


def _resolve_path(base_dir: Path, raw_value: str | None, default_value: Path) -> Path:
	"""Resolve a path from the environment without forcing every path to be absolute."""

	# Keeping path resolution here avoids repeating Windows-specific path handling
	# across the rest of the codebase.
	candidate = Path(raw_value).expanduser() if raw_value else default_value
	if not candidate.is_absolute():
		candidate = (base_dir / candidate).resolve()
	return candidate


def _split_csv(raw_value: str | None, default_value: list[str]) -> list[str]:
	if not raw_value:
		return default_value
	return [item.strip() for item in raw_value.split(",") if item.strip()]


class AppSettings(BaseModel):
	"""Validated settings object used by the entire backend."""

	model_config = ConfigDict(extra="ignore")

	app_name: str = "Jarvis"
	app_version: str = "0.1.0"
	environment: str = "development"
	debug: bool = False
	api_prefix: str = "/api"

	backend_root: Path
	project_root: Path
	logs_dir: Path
	runtime_dir: Path
	audio_input_dir: Path
	audio_output_dir: Path
	temp_dir: Path
	models_dir: Path

	ollama_base_url: str = "http://127.0.0.1:11434"
	ollama_model: str = "llama3.2:3b"
	ollama_system_prompt: str = (
		"You are Jarvis, a concise local AI assistant. Answer clearly and keep "
		"responses short unless the user asks for detail."
	)
	ollama_timeout_seconds: float = 120.0
	ollama_max_retries: int = 2

	whisper_binary_path: Path = Field(default_factory=lambda: Path("whisper.cpp/bin/whisper-cli.exe" if os.name == "nt" else "whisper.cpp/bin/whisper-cli"))
	whisper_model_path: Path = Field(default_factory=lambda: Path("models/whisper/ggml-base.en.bin"))
	whisper_language: str = "en"
	whisper_timeout_seconds: float = 120.0
	whisper_use_gpu: bool = False
	whisper_extra_args: list[str] = Field(default_factory=list)

	piper_binary_path: Path = Field(default_factory=lambda: Path("piper/piper.exe" if os.name == "nt" else "piper/piper"))
	piper_model_path: Path = Field(default_factory=lambda: Path("models/piper/en_US-ryan-high.onnx"))
	piper_timeout_seconds: float = 120.0
	piper_use_cuda: bool = False
	piper_extra_args: list[str] = Field(default_factory=list)

	audio_sample_rate: int = 16000
	audio_channels: int = 1
	audio_chunk_size: int = 1024
	microphone_device_index: int | None = None
	default_capture_seconds: float = 5.0
	playback_device: str | None = None

	cors_allowed_origins: list[str] = Field(
		default_factory=lambda: [
			"http://localhost:3000",
			"http://127.0.0.1:3000",
			"http://localhost:5173",
			"http://127.0.0.1:5173",
			"http://localhost:5174",
			"http://127.0.0.1:5174",
		]
	)
	log_level: str = "INFO"
	log_file_name: str = "jarvis.log"

	@property
	def log_file_path(self) -> Path:
		return self.logs_dir / self.log_file_name

	@classmethod
	def from_env(cls) -> "AppSettings":
		"""Build one settings object from environment variables and stable defaults.

		The helper loads ``.env`` once here so the rest of the code can stay free
		of direct environment lookups.
		"""

		# Loading env vars here keeps configuration centralized and makes the rest
		# of the application read like normal Python instead of environment glue.
		load_dotenv()
		backend_root = Path(__file__).resolve().parents[2]
		project_root = backend_root.parent

		# These folders are created eagerly so later services can write files
		# without each one having to rediscover the directory structure.
		runtime_dir = _resolve_path(backend_root, os.getenv("JARVIS_RUNTIME_DIR"), backend_root / "runtime")
		logs_dir = _resolve_path(backend_root, os.getenv("JARVIS_LOG_DIR"), backend_root / "logs")
		audio_input_dir = _resolve_path(runtime_dir, os.getenv("JARVIS_AUDIO_INPUT_DIR"), runtime_dir / "audio" / "input")
		audio_output_dir = _resolve_path(runtime_dir, os.getenv("JARVIS_AUDIO_OUTPUT_DIR"), runtime_dir / "audio" / "output")
		temp_dir = _resolve_path(runtime_dir, os.getenv("JARVIS_TEMP_DIR"), runtime_dir / "tmp")
		models_dir = _resolve_path(backend_root, os.getenv("JARVIS_MODELS_DIR"), backend_root / "models")

		whisper_binary_path = _resolve_path(backend_root, os.getenv("WHISPER_BINARY_PATH"), backend_root / "whisper.cpp" / "bin" / ("whisper-cli.exe" if os.name == "nt" else "whisper-cli"))
		whisper_model_path = _resolve_path(backend_root, os.getenv("WHISPER_MODEL_PATH"), models_dir / "whisper" / "ggml-base.en.bin")
		piper_binary_path = _resolve_path(backend_root, os.getenv("PIPER_BINARY_PATH"), backend_root / ("piper.exe" if os.name == "nt" else "piper"))
		piper_model_path = _resolve_path(backend_root, os.getenv("PIPER_MODEL_PATH"), models_dir / "piper" / "en_US-ryan-high.onnx")

		settings = cls(
			app_name=os.getenv("JARVIS_APP_NAME", "Jarvis"),
			app_version=os.getenv("JARVIS_APP_VERSION", "0.1.0"),
			environment=os.getenv("JARVIS_ENVIRONMENT", "development"),
			debug=os.getenv("JARVIS_DEBUG", "false").strip().lower() in {"1", "true", "yes", "on"},
			api_prefix=os.getenv("JARVIS_API_PREFIX", "/api"),
			backend_root=backend_root,
			project_root=project_root,
			logs_dir=logs_dir,
			runtime_dir=runtime_dir,
			audio_input_dir=audio_input_dir,
			audio_output_dir=audio_output_dir,
			temp_dir=temp_dir,
			models_dir=models_dir,
			ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
			ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2:3b-instruct"),
			ollama_system_prompt=os.getenv(
				"OLLAMA_SYSTEM_PROMPT",
				"You are Jarvis, a concise local AI assistant. Answer clearly and keep responses short unless the user asks for detail.",
			),
			ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120")),
			ollama_max_retries=int(os.getenv("OLLAMA_MAX_RETRIES", "2")),
			whisper_binary_path=whisper_binary_path,
			whisper_model_path=whisper_model_path,
			whisper_language=os.getenv("WHISPER_LANGUAGE", "en"),
			whisper_timeout_seconds=float(os.getenv("WHISPER_TIMEOUT_SECONDS", "120")),
			whisper_use_gpu=os.getenv("WHISPER_USE_GPU", "false").strip().lower() in {"1", "true", "yes", "on"},
			whisper_extra_args=_split_csv(os.getenv("WHISPER_EXTRA_ARGS"), []),
			piper_binary_path=piper_binary_path,
			piper_model_path=piper_model_path,
			piper_timeout_seconds=float(os.getenv("PIPER_TIMEOUT_SECONDS", "120")),
			piper_use_cuda=os.getenv("PIPER_USE_CUDA", "false").strip().lower() in {"1", "true", "yes", "on"},
			piper_extra_args=_split_csv(os.getenv("PIPER_EXTRA_ARGS"), []),
			audio_sample_rate=int(os.getenv("AUDIO_SAMPLE_RATE", "16000")),
			audio_channels=int(os.getenv("AUDIO_CHANNELS", "1")),
			audio_chunk_size=int(os.getenv("AUDIO_CHUNK_SIZE", "1024")),
			microphone_device_index=(int(os.getenv("MICROPHONE_DEVICE_INDEX")) if os.getenv("MICROPHONE_DEVICE_INDEX") else None),
			default_capture_seconds=float(os.getenv("DEFAULT_CAPTURE_SECONDS", "5")),
			playback_device=os.getenv("PLAYBACK_DEVICE"),
			cors_allowed_origins=_split_csv(
				os.getenv("CORS_ALLOWED_ORIGINS"),
				[
					"http://localhost:3000",
					"http://127.0.0.1:3000",
					"http://localhost:5173",
					"http://127.0.0.1:5173",
					"http://localhost:5174",
					"http://127.0.0.1:5174",
				],
			),
			log_level=os.getenv("JARVIS_LOG_LEVEL", "INFO"),
			log_file_name=os.getenv("JARVIS_LOG_FILE", "jarvis.log"),
		)
		settings.ensure_directories()
		return settings

	def ensure_directories(self) -> None:
		"""Create runtime folders up front so services can write files safely."""

		# This is a small startup-time cost that prevents scattered mkdir calls in
		# the rest of the pipeline.
		for directory in (
			self.logs_dir,
			self.runtime_dir,
			self.audio_input_dir,
			self.audio_output_dir,
			self.temp_dir,
			self.models_dir,
		):
			directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
	"""Return the single settings instance used throughout the process."""

	return AppSettings.from_env()
