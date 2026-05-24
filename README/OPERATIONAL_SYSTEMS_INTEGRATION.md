"""
INTEGRATION GUIDE: How to wire all 6 operational systems into main.py

BUILD COMPLETE! All 6 foundation systems created:

1. ✅ Health State Manager - Track real runtime health of all services
2. ✅ Application Lifecycle Manager - Coordinate startup/shutdown
3. ✅ Request ID Middleware - Trace requests end-to-end
4. ✅ Latency Tracking System - Measure performance at each stage
5. ✅ Structured Error Responses - Return consistent error messages
6. ✅ Runtime Path Centralization - Single source of truth for paths

NEXT STEP: Integrate into main.py

The following shows how to use all 6 systems together.

=================================================================================
STEP 1: Import All Systems
=================================================================================

from app.core.health_manager import get_health_manager
from app.core.lifecycle import get_lifecycle_manager
from app.api.middleware import RequestIDMiddleware, get_contextual_logger
from app.utils.latency_tracker import LatencyTracker, track_latency_async
from app.schemas.error_schema import ErrorFactory, ErrorDetail
from app.core.paths import get_runtime_paths

=================================================================================
STEP 2: Initialize Paths at Startup
=================================================================================

# In main.py, at the very top of lifespan startup:

paths = get_runtime_paths()
paths.log_paths()

validation = paths.validate_critical_paths()
for name, (exists, path) in validation.items():
    status = "✓" if exists else "✗"
    logger.info(f"{status} {name}: {path}")

=================================================================================
STEP 3: Add Request ID Middleware
=================================================================================

# In main.py, after creating FastAPI app:

app = FastAPI(title="Jarvis", lifespan=lifespan)

# ADD THIS LINE:
app.add_middleware(RequestIDMiddleware)

# Now every request gets a unique request_id automatically
# And it's available via get_request_id() in any code

=================================================================================
STEP 4: Register Startup Phases with Lifecycle Manager
=================================================================================

# In lifespan startup function:

lifecycle = get_lifecycle_manager()
health = get_health_manager()

# Register startup phases in order
lifecycle.register_startup_phase("Load Configuration", load_config)
lifecycle.register_startup_phase("Initialize Logging", init_logging)
lifecycle.register_startup_phase("Initialize Whisper STT", init_stt)
lifecycle.register_startup_phase("Initialize Ollama LLM", init_ollama)
lifecycle.register_startup_phase("Initialize Audio Manager", init_audio)
lifecycle.register_startup_phase("Initialize TTS", init_tts)

# Run all phases with error handling
startup_ok = await lifecycle.run_startup()

if not startup_ok:
    startup_results = lifecycle.get_startup_results()
    for phase_name, result in startup_results.items():
        if not result.success:
            logger.error(f"Startup failed at {phase_name}: {result.message}")
            if result.error:
                logger.error(f"Error details: {result.error}")
    
    # Still yield (app started in degraded mode) or raise to kill startup
    # Your choice based on which phases are critical
    logger.warning("Application started in degraded mode")

# Log startup summary
logger.info(lifecycle.get_startup_summary())

=================================================================================
STEP 5: Update Services to Use Health Manager
=================================================================================

# Example: In app/voice/stt_service.py

from app.core.health_manager import get_health_manager
from app.api.middleware import get_contextual_logger
from app.utils.latency_tracker import track_latency_async

logger = get_contextual_logger(__name__)
health = get_health_manager()

async def transcribe(audio_data: bytes) -> str:
    async with track_latency_async("STT transcription", logger):
        try:
            # Validate Whisper binary exists
            if not whisper_binary.exists():
                health.set_unhealthy("whisper", "Binary not found")
                raise WhisperError(f"Binary not found: {whisper_binary}")
            
            # Run transcription
            result = subprocess.run([str(whisper_binary), audio_file], ...)
            
            # Mark as healthy
            health.set_healthy("whisper", "STT ready")
            return result.stdout
        
        except Exception as e:
            health.set_unhealthy("whisper", f"Transcription failed: {str(e)}")
            logger.error(f"STT failed: {e}")
            raise

=================================================================================
STEP 6: Update API Routes to Use Error Responses
=================================================================================

# Example: In app/api/routes/tool_routes.py

from app.api.middleware import get_request_id, get_contextual_logger
from app.schemas.error_schema import ErrorFactory
from app.utils.latency_tracker import track_latency_async

router = APIRouter()
logger = get_contextual_logger(__name__)

@router.post("/transcribe")
async def transcribe_audio(audio: UploadFile):
    request_id = get_request_id()
    
    try:
        if not audio or audio.size == 0:
            error = ErrorFactory.stt_no_audio(request_id)
            raise error.to_http_exception()
        
        audio_data = await audio.read()
        
        async with track_latency_async("transcription", logger):
            result = await stt_service.transcribe(audio_data)
        
        return {"transcription": result, "request_id": request_id}
    
    except WhisperError as e:
        error = ErrorFactory.stt_unavailable(request_id, str(e))
        raise error.to_http_exception()
    
    except TimeoutError:
        error = ErrorFactory.stt_timeout(request_id, timeout_seconds=30)
        raise error.to_http_exception()
    
    except Exception as e:
        error = ErrorFactory.internal_error(request_id, type(e).__name__)
        logger.error(f"Unexpected error: {e}")
        raise error.to_http_exception()

=================================================================================
STEP 7: Log Latency Summary at End of Request
=================================================================================

# In your lifespan or middleware, log summary after response sent:

# Option 1: Custom lifespan context
@asynccontextmanager
async def add_request_latency_logging(app: FastAPI):
    yield
    
    # After response, log latencies
    latency_tracker = LatencyTracker.current_request_latencies()
    if latency_tracker:
        logger.info(f"Request latencies:\n{latency_tracker.summary()}")
        LatencyTracker.clear()

# Option 2: In middleware after response:
async def dispatch(self, request: Request, call_next: Callable):
    LatencyTracker.init_request(request_id)  # Add this line
    
    response = await call_next(request)
    
    # Log latencies at end
    LatencyTracker.log_summary(logger)
    LatencyTracker.clear()
    
    return response

=================================================================================
EXAMPLE: COMPLETE REQUEST FLOW WITH ALL 6 SYSTEMS
=================================================================================

User sends request: POST /transcribe with audio file

1. RequestIDMiddleware intercepts
   → Generates request_id = "req-a1b2c3d4e5f6"
   → Stores in context
   → Calls LatencyTracker.init_request(request_id)

2. Route handler begins
   logger = get_contextual_logger(__name__)
   → Automatically includes request_id in logs
   
3. Check health
   health = get_health_manager()
   whisper_status = health.get_service_health("whisper")
   if whisper_status.status == HealthStatus.UNHEALTHY:
       → Return error with request_id

4. Start latency tracking
   async with track_latency_async("transcription", logger):
       → Logs: [req-a1b2c3d4e5f6] Starting transcription
       → Measures time automatically

5. Run transcription
   result = await stt_service.transcribe(audio_data)
   → Exits latency tracker
   → Logs: [req-a1b2c3d4e5f6] Transcription: 1234ms

6. Update health if needed
   health.set_degraded("whisper", "Took longer than expected", latency_ms=1234)

7. Return response
   return {"transcription": result, "request_id": request_id}

8. Middleware logs summary
   → Logs: [req-a1b2c3d4e5f6] Request latencies:
   →       Transcription: 1234.0ms
   →       Total: 1234.0ms

Later, if something goes wrong:
   → Grep logs: grep "req-a1b2c3d4e5f6" /logs/jarvis.log
   → See entire request flow
   → Identify exactly where it failed
   → Correlate with health manager history

=================================================================================
INTEGRATION CHECKLIST
=================================================================================

Before you wire everything in, verify:

□ All 6 files created (check file list below)
□ No syntax errors (run tests or import check)
□ Can import all modules without errors
□ main.py imports work
□ Singleton pattern works (imports don't conflict)

Files created:
- app/core/health_manager.py (Health State Manager)
- app/core/lifecycle.py (Application Lifecycle Manager)
- app/api/middleware.py (Request ID Middleware)
- app/utils/latency_tracker.py (Latency Tracking System)
- app/schemas/error_schema.py (Structured Error Responses)
- app/core/paths.py (Runtime Path Centralization)

=================================================================================
WHY THESE 6 SYSTEMS MATTER (PRODUCTION PERSPECTIVE)
=================================================================================

System 1: Health Manager
  → Know immediately if a service dies
  → Don't retry failing services unnecessarily
  → Return 503 (temporarily unavailable) not 500 (permanent error)

System 2: Lifecycle Manager
  → Initialize services in correct order (can't do LLM before models loaded)
  → Shutdown in reverse order (cleanup dependencies properly)
  → Report exactly what failed and why

System 3: Request ID Middleware
  → When 10 simultaneous requests, logs are useless without IDs
  → AWS/Google/Datadog all do this (massive companies)
  → Debugging in production requires this

System 4: Latency Tracking
  → Know if STT is slow (1s), LLM is slow (3s), or TTS is slow (0.5s)
  → Can't optimize if you don't measure
  → Identify performance regressions immediately

System 5: Structured Errors
  → Client knows why request failed (not just "500 error")
  → Client knows if it can retry (503 = yes, 401 = no)
  → Support can use request_id to find root cause

System 6: Path Centralization
  → Paths work in Docker, CI/CD, different machines
  → No "works on my machine but not in production"
  → Single place to change paths (if models move, etc.)

TOGETHER: A production-grade observability foundation.

Next phase (NOT YET): Advanced AI features (Ollama integration, RAG, agents, etc.)
Current phase: Stability and observability (TODAY).

=================================================================================
"""
