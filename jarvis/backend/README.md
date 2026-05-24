# Jarvis Backend - API Server

The FastAPI backend handling all voice processing, AI orchestration, and service management.

## Architecture Overview

```
app/
├── ai/                      # LLM integration
│   ├── llm_service.py       # Ollama LLM interface
│   ├── model_router.py      # Model selection logic
│   ├── prompt_manager.py    # Prompt templates
│   └── response_parser.py   # Response parsing
│
├── api/                     # REST API layer
│   ├── routes/              # Endpoint handlers
│   │   ├── health_routes.py
│   │   ├── voice_routes.py
│   │   └── chat_routes.py
│   └── dependencies.py      # Dependency injection
│
├── voice/                   # Speech processing
│   ├── stt_service.py       # Whisper STT (with validation)
│   ├── tts_service.py       # Piper TTS
│   ├── audio_manager.py     # Audio I/O
│   ├── wakeword_service.py  # Wake word detection
│   └── *_manager.py         # Audio device management
│
├── services/                # Business logic
│   ├── assistant_service.py # Main orchestration
│   ├── context_service.py   # Conversation context
│   ├── conversation_service.py  # Chat history
│   ├── orchestration_service.py # Pipeline coordination
│   └── session_service.py   # User session management
│
├── core/                    # Infrastructure
│   ├── config.py            # Settings & configuration
│   ├── logger.py            # Structured logging
│   ├── exceptions.py        # Custom exceptions
│   └── constants.py         # Constants
│
├── database/                # Data persistence
│   ├── sqlite_client.py     # SQLite wrapper
│   ├── models.py            # ORM models
│   └── migrations/          # Database migrations
│
├── memory/                  # Vector memory
│   ├── chroma_client.py     # Vector DB integration
│   ├── memory_service.py    # Embeddings & retrieval
│   └── embeddings_cache.py  # Cache layer
│
├── security/                # Safety & validation
│   ├── command_guard.py     # Command injection prevention
│   ├── validator.py         # Input validation
│   ├── antivirus_service.py # Threat detection
│   ├── permissions.py       # Access control
│   └── sandbox.py           # Execution sandbox
│
├── tools/                   # Available tools
│   ├── system_tools/        # File, process operations
│   ├── browser_tools/       # Web browsing
│   ├── media_tools/         # Media operations
│   └── registry/            # Tool registration
│
├── schemas/                 # Pydantic models
│   ├── ai_schema.py         # AI request/response
│   ├── tool_schema.py       # Tool definitions
│   └── voice_schema.py      # Voice I/O schemas
│
└── main.py                  # FastAPI app entry
```

## Startup Pipeline

```
uvicorn starts app.main:app
    ↓
Load configuration (AppSettings)
    ↓
Initialize logging
    ↓
Create services in lifespan:
    ├── AudioManager (audio device enumeration)
    ├── OllamaLLMService (LLM connection test)
    ├── WhisperCppSTTService (dependency validation) ← Fail-fast here if issues
    ├── PiperTTSService (TTS validation)
    └── AssistantService (orchestrator, depends on above)
    ↓
Mount routes
    ↓
Server ready at http://127.0.0.1:8000
```

## Key Service: WhisperCppSTTService

Speech-to-text service with comprehensive startup validation.

### Validation Layers (runs at __init__)

1. **Binary Path Validation** - Checks binary exists, is a file, has .exe on Windows
2. **Execute Permissions** - Verifies execute permissions
3. **Binary Response Test** - Runs `--help` to verify binary works
4. **Model Validation** - Checks model file exists and is readable
5. **Output Directory** - Ensures transcription output directory is writable

If ANY validation fails, the service raises `ConfigurationError` with:
- What failed specifically
- Expected path/configuration
- Why it matters
- Step-by-step fix instructions

### Why Startup Validation Matters

Without startup validation, errors appear later:
- User clicks microphone ❌ (works)
- User records audio ❌ (works)
- User clicks transcribe → **crash** ❌ (missing binary found now!)

With fail-fast validation:
- Backend starts → detects missing binary immediately
- Clear diagnostic message
- User knows exactly what to fix before attempting transcription

### Usage

```python
from app.core.config import AppSettings
from app.voice.stt_service import WhisperCppSTTService

settings = AppSettings.from_env()
stt_service = WhisperCppSTTService(settings)  # Validates immediately

# If we get here, binary & model are confirmed working
transcript = stt_service.transcribe(Path("audio.wav"))
```

## API Endpoints

### Health

```http
GET /api/health
```

Response:
```json
{
  "status": "ok",
  "services": {
    "stt": "ready",
    "tts": "ready",
    "llm": "ready"
  },
  "version": "0.1.0"
}
```

### Voice Transcription

```http
POST /api/voice/transcribe
Content-Type: multipart/form-data

file: <audio.wav>
language: en (optional)
```

Response:
```json
{
  "transcript": "What is the capital of France?",
  "language": "en",
  "confidence": 0.95,
  "duration_ms": 3500
}
```

### Text-to-Speech

```http
POST /api/voice/synthesize
Content-Type: application/json

{
  "text": "The capital of France is Paris.",
  "output_file": "response.wav"
}
```

Response:
```json
{
  "file": "response.wav",
  "duration_ms": 2100,
  "size_bytes": 67200
}
```

### Chat

```http
POST /api/chat/message
Content-Type: application/json

{
  "user_input": "What is the capital of France?",
  "use_voice": true,
  "session_id": "user-123"
}
```

Response:
```json
{
  "response": "The capital of France is Paris.",
  "audio_file": "response.wav",
  "model": "llama3.2:3b-instruct"
}
```

## Configuration

See `app/core/config.py` for all settings.

### Important Environment Variables

```env
# Whisper STT
WHISPER_BINARY_PATH=jarvis/backend/whisper.cpp/bin/whisper-cli.exe
WHISPER_MODEL_PATH=jarvis/backend/models/whisper/ggml-base.en.bin
WHISPER_LANGUAGE=en
WHISPER_USE_GPU=false
WHISPER_TIMEOUT_SECONDS=120

# Ollama LLM
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.2:3b-instruct
OLLAMA_TIMEOUT_SECONDS=120

# Piper TTS
PIPER_BINARY_PATH=piper/piper.exe
PIPER_MODEL_PATH=jarvis/backend/models/piper/en_US-ryan-high.onnx

# Logging
LOG_LEVEL=INFO
DEBUG=false
```

## Running the Backend

### Development Mode

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Features:
- Auto-reload on code changes
- Debug traceback on errors
- Detailed logging

### Production Mode

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

Features:
- Multiple worker processes
- No auto-reload
- Production-ready error handling

## Development Guide

### Adding a New API Endpoint

1. Create route handler in `app/api/routes/new_routes.py`
2. Define request/response schemas in `app/schemas/`
3. Add business logic in `app/services/`
4. Import and include router in `app/main.py`

Example:

```python
# app/api/routes/example_routes.py
from fastapi import APIRouter, HTTPException
from app.core.logger import get_logger

router = APIRouter(prefix="/api/example", tags=["example"])
logger = get_logger(__name__)

@router.get("/test")
async def test_endpoint():
    logger.info("Test endpoint called")
    return {"message": "Hello"}
```

Then in `app/main.py`:

```python
from app.api.routes import example_router
app.include_router(example_router)
```

### Adding Logging

```python
from app.core.logger import get_logger

logger = get_logger(__name__)

logger.info("Information message")
logger.warning("Warning message")
logger.error("Error message")
logger.debug("Debug message")
```

Logs go to: `backend/logs/jarvis.log`

### Error Handling

Use custom exceptions from `app/core/exceptions.py`:

```python
from app.core.exceptions import ConfigurationError, ExternalServiceError

# Configuration issues
raise ConfigurationError("Model path not found: /path/to/model")

# External service failures
raise ExternalServiceError("Ollama service is down")
```

## Dependencies

### Core Dependencies

- `fastapi` - Web framework
- `uvicorn` - ASGI server
- `pydantic` - Data validation
- `python-dotenv` - Environment variables

### AI/Voice Dependencies

- `sounddevice` - Audio input/output
- `soundfile` - Audio file I/O
- `numpy` - Numerical computing
- `librosa` - Audio processing
- `openai-whisper` - Speech recognition models
- `ollama` - LLM client
- `chromadb` - Vector database

### Database

- `sqlalchemy` - ORM
- `sqlite3` - Database

### Utilities

- `pydantic[dotenv]` - Config management
- `python-multipart` - File uploads
- `aiofiles` - Async file I/O

Install all: `pip install -r requirements.txt`

## Troubleshooting

### Backend Won't Start

Check logs:
```powershell
Get-Content logs/jarvis.log -Tail 50
```

### Validation Failures

Run diagnostics:
```powershell
python test_stt_diagnostics.py
```

Shows all validation checks with pass/fail status.

### Port Already in Use

```powershell
# Find process using port 8000
Get-NetTCPConnection -LocalPort 8000

# Use different port
python -m uvicorn app.main:app --port 8001
```

### API Returns 500 Error

1. Check backend logs: `logs/jarvis.log`
2. Run with `--debug` for full tracebacks
3. Test individual services

## Testing

### Run Tests

```powershell
pytest tests/
```

### Run Specific Test

```powershell
pytest tests/voice/test_stt_service.py -v
```

### Coverage

```powershell
pytest --cov=app tests/
```

## Performance

### Profiling

```python
from app.core.logger import get_logger
import cProfile, pstats

logger = get_logger(__name__)
profiler = cProfile.Profile()
# ... code to profile ...
stats = pstats.Stats(profiler)
stats.print_stats()
```

### Optimization Tips

1. **Batch transcriptions** - Process multiple audio files together
2. **Cache embeddings** - Reuse vector embeddings when possible
3. **Enable GPU** - Set `WHISPER_USE_GPU=true` if CUDA available
4. **Reduce model size** - Use `whisper-base` instead of `whisper-large`
5. **Connection pooling** - Reuse Ollama client across requests

## Deployment

### Docker

See `Dockerfile` for containerization.

### Environment Setup for Production

```powershell
# Set production variables
$env:JARVIS_ENVIRONMENT = "production"
$env:JARVIS_DEBUG = "false"
$env:LOG_LEVEL = "WARNING"

# Start with multiple workers
python -m uvicorn app.main:app --workers 4
```

## Resources

- FastAPI docs: https://fastapi.tiangolo.com/
- Whisper.cpp: https://github.com/ggerganov/whisper.cpp
- Ollama: https://ollama.ai/
- Piper TTS: https://github.com/rhasspy/piper

---

**Need Help?**

- Check logs: `logs/jarvis.log`
- Run diagnostics: `python test_stt_diagnostics.py`
- Review errors: `app/core/exceptions.py`
- Test endpoints: See "API Endpoints" above
