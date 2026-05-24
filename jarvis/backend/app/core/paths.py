"""
Runtime Path Manager: Centralize all file path construction.

WHY THIS EXISTS:
  BAD (scattered paths):
    # app/voice/stt_service.py
    binary_path = "models/whisper.cpp"
    
    # app/voice/wakeword_service.py
    model_path = "./models/wakeword"
    
    # tests/test_stt.py
    test_path = "../models/whisper.cpp"
    
    Problems:
    - Paths are RELATIVE to different working directories
    - Moving code to different module breaks path
    - Running from different directories fails
    - No validation that paths exist
    - No idea which path is correct
  
  GOOD (centralized):
    # app/core/paths.py - SINGLE SOURCE OF TRUTH
    runtime_paths = RuntimePaths()
    
    binary_path = runtime_paths.get_whisper_binary()
    # → /absolute/path/to/whisper.cpp
    
    model_path = runtime_paths.get_whisper_model()
    # → /absolute/path/to/model.bin
    
    Benefits:
    - All paths ABSOLUTE (work from anywhere)
    - Single place to change path structure
    - Validation built in
    - No relative path confusion

PHILOSOPHY:
  Paths should be:
  1. ABSOLUTE (never relative) - /full/path/not/relative/path
  2. VALIDATED (checked at startup) - not "hope file exists"
  3. CENTRALIZED (one place to define) - not scattered everywhere
  4. CONSISTENT (same logic for all) - not ad-hoc per service

PRODUCTION INSIGHT:
  Docker containers, cloud deployments, CI/CD systems all need
  paths to work regardless of current working directory.
  Absolute paths + centralized config = deployable systems.
  Relative paths = "works on my machine but breaks in production".
"""

import logging
from pathlib import Path
from typing import Optional
from dataclasses import dataclass
from app.core.logger import get_logger

logger = get_logger(__name__)


@dataclass
class RuntimePaths:
    """
    Centralized path management for all runtime files.
    
    EXAMPLE:
        paths = RuntimePaths()
        
        # Get paths
        whisper_binary = paths.get_whisper_binary()
        model_dir = paths.get_models_directory()
        log_file = paths.get_log_file()
        
        # All return absolute Path objects
        print(whisper_binary)  # /path/to/project/models/whisper.cpp
        print(model_dir)       # /path/to/project/models
    """
    
    # Base directory (project root)
    project_root: Path
    backend_dir: Path
    models_dir: Path
    logs_dir: Path
    runtime_dir: Path
    
    def __init__(self, project_root: Optional[Path] = None):
        """
        Initialize path manager.
        
        Args:
            project_root: Root directory of Jarvis project.
                         If not provided, will auto-detect from this file's location.
        
        EXAMPLE:
            # Auto-detect from file location
            paths = RuntimePaths()
            
            # Or specify explicitly
            paths = RuntimePaths(Path("/path/to/Jarvis"))
        """
        if project_root is None:
            # Auto-detect: go up from this file until we find the backend directory
            # This file is at: /path/to/Jarvis/jarvis/backend/app/core/paths.py
            # So we go up 4 levels to reach /path/to/Jarvis
            current_file = Path(__file__)
            # Go up 4 levels: paths.py → core → app → backend → jarvis → Jarvis
            self.project_root = current_file.parents[4]
        else:
            self.project_root = Path(project_root)
        
        # Define directory structure
        self.backend_dir = self.project_root / "jarvis" / "backend"
        self.models_dir = self.backend_dir / "models"
        self.logs_dir = self.backend_dir / "logs"
        self.runtime_dir = self.backend_dir / "runtime"
        
        # Validate structure on init
        self._validate_or_create_directories()
    
    def _validate_or_create_directories(self):
        """Ensure all directories exist, create if missing."""
        directories = [
            (self.models_dir, "Models directory"),
            (self.logs_dir, "Logs directory"),
            (self.runtime_dir, "Runtime directory"),
        ]
        
        for directory, description in directories:
            if not directory.exists():
                logger.info(f"Creating {description}: {directory}")
                directory.mkdir(parents=True, exist_ok=True)
            else:
                logger.debug(f"{description} exists: {directory}")
    
    # ============ WHISPER (STT) PATHS ============
    
    def get_whisper_binary(self) -> Path:
        """
        Get path to Whisper.cpp binary.
        
        Returns:
            Path to whisper.cpp executable
        
        EXAMPLE:
            binary = paths.get_whisper_binary()
            # → /path/to/Jarvis/jarvis/backend/models/whisper.cpp
        """
        # Check multiple possible locations
        candidates = [
            self.models_dir / "whisper.cpp",
            self.models_dir / "whisper",
            self.models_dir / "main.exe" if Path("models/main.exe").exists() else None,
        ]
        
        for path in candidates:
            if path and path.exists():
                logger.debug(f"Found Whisper binary at: {path}")
                return path
        
        # If no binary found, return preferred location
        # (will fail with helpful error message when trying to use)
        return self.models_dir / "whisper.cpp"
    
    def get_whisper_model(self) -> Path:
        """
        Get path to Whisper model file.
        
        Returns:
            Path to model (e.g., ggml-base.bin)
        
        EXAMPLE:
            model = paths.get_whisper_model()
            # → /path/to/Jarvis/jarvis/backend/models/ggml-base.bin
        """
        # Look for any ggml model file
        whisper_models = list(self.models_dir.glob("ggml-*.bin"))
        
        if whisper_models:
            model = whisper_models[0]
            logger.debug(f"Found Whisper model: {model.name}")
            return model
        
        # If not found, return expected location
        return self.models_dir / "ggml-base.bin"
    
    # ============ OLLAMA (LLM) PATHS ============
    
    def get_ollama_data_dir(self) -> Path:
        """
        Get Ollama data directory.
        
        Ollama stores models at:
        - Linux: ~/.ollama
        - macOS: ~/.ollama
        - Windows: C:\\Users\\{username}\\.ollama
        
        This uses OS-specific defaults.
        
        Returns:
            Path to Ollama data directory
        """
        import os
        import platform
        
        # Use OLLAMA_HOME env var if set
        if "OLLAMA_HOME" in os.environ:
            return Path(os.environ["OLLAMA_HOME"])
        
        # Otherwise use OS defaults
        home = Path.home()
        
        if platform.system() == "Windows":
            # Windows: C:\Users\{username}\.ollama
            return home / ".ollama"
        else:
            # Linux/macOS: ~/.ollama
            return home / ".ollama"
    
    # ============ LOG PATHS ============
    
    def get_log_file(self) -> Path:
        """
        Get main application log file.
        
        Returns:
            Path to jarvis.log
        
        EXAMPLE:
            log_path = paths.get_log_file()
            # → /path/to/Jarvis/jarvis/backend/logs/jarvis.log
        """
        return self.logs_dir / "jarvis.log"
    
    def get_stt_log_file(self) -> Path:
        """Get STT service log file."""
        return self.logs_dir / "stt.log"
    
    def get_llm_log_file(self) -> Path:
        """Get LLM service log file."""
        return self.logs_dir / "llm.log"
    
    # ============ RUNTIME DIRECTORIES ============
    
    def get_audio_input_dir(self) -> Path:
        """
        Get directory for audio input files.
        
        Returns:
            Path to runtime/audio/input
        """
        audio_input = self.runtime_dir / "audio" / "input"
        audio_input.mkdir(parents=True, exist_ok=True)
        return audio_input
    
    def get_audio_output_dir(self) -> Path:
        """
        Get directory for audio output files.
        
        Returns:
            Path to runtime/audio/output
        """
        audio_output = self.runtime_dir / "audio" / "output"
        audio_output.mkdir(parents=True, exist_ok=True)
        return audio_output
    
    def get_temp_dir(self) -> Path:
        """
        Get temporary working directory.
        
        Returns:
            Path to runtime/tmp
        """
        tmp = self.runtime_dir / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        return tmp
    
    # ============ CACHE/DATABASE PATHS ============
    
    def get_database_path(self) -> Path:
        """
        Get SQLite database path.
        
        Returns:
            Path to sqlite database file
        
        EXAMPLE:
            db_path = paths.get_database_path()
            # → /path/to/Jarvis/jarvis/backend/database.db
        """
        return self.backend_dir / "jarvis.db"
    
    def get_embeddings_cache_path(self) -> Path:
        """
        Get embeddings cache path.
        
        Returns:
            Path to embeddings cache directory
        """
        cache_dir = self.runtime_dir / "embeddings_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir
    
    # ============ VALIDATION ============
    
    def validate_critical_paths(self) -> dict:
        """
        Validate that all critical paths exist.
        
        Returns:
            Dict of {path_name: (exists, path)}
        
        EXAMPLE:
            paths = RuntimePaths()
            validation = paths.validate_critical_paths()
            
            for name, (exists, path) in validation.items():
                status = "✓" if exists else "✗"
                print(f"{status} {name}: {path}")
        """
        critical_paths = {
            "Whisper binary": self.get_whisper_binary(),
            "Whisper model": self.get_whisper_model(),
            "Models directory": self.models_dir,
            "Logs directory": self.logs_dir,
            "Runtime directory": self.runtime_dir,
        }
        
        return {
            name: (path.exists(), path)
            for name, path in critical_paths.items()
        }
    
    def log_paths(self):
        """Log all important paths (useful for debugging)."""
        logger.info("=== RUNTIME PATHS ===")
        logger.info(f"Project root: {self.project_root}")
        logger.info(f"Backend dir: {self.backend_dir}")
        logger.info(f"Models dir: {self.models_dir}")
        logger.info(f"Logs dir: {self.logs_dir}")
        logger.info(f"Runtime dir: {self.runtime_dir}")
        logger.info(f"Log file: {self.get_log_file()}")
        logger.info(f"Database: {self.get_database_path()}")
        logger.info(f"Whisper binary: {self.get_whisper_binary()}")
        logger.info(f"Whisper model: {self.get_whisper_model()}")


# Singleton instance
_runtime_paths: Optional[RuntimePaths] = None


def get_runtime_paths(project_root: Optional[Path] = None) -> RuntimePaths:
    """
    Get the singleton RuntimePaths instance.
    
    EXAMPLE:
        # First call (creates instance)
        paths = get_runtime_paths()
        
        # Subsequent calls (returns same instance)
        paths2 = get_runtime_paths()
        assert paths is paths2  # Same object
    
    EDUCATIONAL NOTE:
        Singleton pattern: Only one instance of RuntimePaths exists.
        All code uses the same paths, ensures consistency.
    """
    global _runtime_paths
    
    if _runtime_paths is None:
        _runtime_paths = RuntimePaths(project_root)
        _runtime_paths.log_paths()
    
    return _runtime_paths
