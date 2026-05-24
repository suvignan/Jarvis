"""
=================================================================================
PHASE 2 COMPLETION: OPERATIONAL INFRASTRUCTURE FOUNDATION
=================================================================================

Date: 2024
Status: ✅ COMPLETE

All 6 foundational operational systems implemented and documented.
Backend now has production-grade observability, error handling, and debugging.

=================================================================================
6 SYSTEMS COMPLETED
=================================================================================

1. HEALTH STATE MANAGER (app/core/health_manager.py)
   Purpose: Track real runtime health of every service
   Status: Healthy, Degraded, Unhealthy, Unknown
   Services: API, Whisper (STT), Ollama (LLM), Audio, TTS
   
   Example:
   - Whisper: Healthy, latency 1200ms, 0 errors
   - Ollama: Degraded, latency 5000ms, occasionally timing out
   - TTS: Unhealthy, offline, 12 consecutive errors
   
   Prevents: Retrying failing services, returning wrong error codes

2. APPLICATION LIFECYCLE MANAGER (app/core/lifecycle.py)
   Purpose: Coordinate startup/shutdown in correct order
   Pattern: Register phases, run with error handling
   Benefits: Ensures dependencies initialized before use
   
   Startup sequence (example):
   1. Load configuration
   2. Initialize logging
   3. Download/validate Whisper binary and model
   4. Download/validate Ollama model
   5. Initialize audio input device
   6. Initialize TTS engine
   
   Shutdown (reverse order):
   - Cleanup TTS
   - Cleanup audio
   - Cleanup Ollama
   - Cleanup Whisper
   - Cleanup logging
   
   Prevents: Using uninitialized services, improper cleanup, cascading failures

3. REQUEST ID MIDDLEWARE (app/api/middleware.py)
   Purpose: Trace individual requests through entire pipeline
   Pattern: Auto-generate unique ID for each request
   Logging: All logs include request ID automatically
   
   Example flow:
   [req-a1b2c3d4] User sends audio
   [req-a1b2c3d4] STT started
   [req-a1b2c3d4] STT completed (1.2s)
   [req-a1b2c3d4] LLM started
   [req-a1b2c3d4] LLM completed (2.8s)
   [req-a1b2c3d4] TTS started
   [req-a1b2c3d4] TTS completed (0.9s)
   [req-a1b2c3d4] Response sent
   
   Debug: grep "req-a1b2c3d4" logs/ → see entire request flow
   
   Prevents: Log confusion with 10 simultaneous requests, debugging nightmares

4. LATENCY TRACKING SYSTEM (app/utils/latency_tracker.py)
   Purpose: Measure execution time for each operation
   Pattern: Context managers (async & sync), decorators
   Aggregation: Per-request summary automatically
   
   Example summary:
   Request latencies:
     STT transcription: 1200.5ms
     LLM inference: 2850.3ms
     TTS synthesis: 950.2ms
     Total: 5000.0ms
   
   Use cases:
   - Identify slow operations
   - Detect performance regressions
   - Monitor 95th percentile latencies
   - Optimize bottlenecks
   
   Prevents: Flying blind on performance, undetected slowdowns

5. STRUCTURED ERROR RESPONSES (app/schemas/error_schema.py)
   Purpose: Return consistent, helpful error messages
   Pattern: Error codes, stages, retry hints, request IDs
   HTTP Codes: 400 (client), 503 (server), 429 (overloaded), etc.
   
   Example error:
   {
     "request_id": "req-abc123",
     "error_code": "STT_SERVICE_UNAVAILABLE",
     "message": "Speech-to-text service offline",
     "stage": "transcription",
     "http_status": 503,
     "retry_after": 30,
     "details": "Whisper binary not found at /path/to/whisper.cpp"
   }
   
   Client benefits: Knows it's temporary (503), can retry after 30s
   Support benefits: request_id links to logs, exact error in details
   
   Prevents: Generic 500 errors, client confusion, unhelpful error messages

6. RUNTIME PATH CENTRALIZATION (app/core/paths.py)
   Purpose: Single source of truth for all file paths
   Pattern: Singleton RuntimePaths, absolute paths only
   Navigation: Auto-detect project structure from file location
   
   Example paths:
   - /path/to/Jarvis/jarvis/backend/models/whisper.cpp
   - /path/to/Jarvis/jarvis/backend/models/ggml-base.bin
   - /path/to/Jarvis/jarvis/backend/logs/jarvis.log
   - /path/to/Jarvis/jarvis/backend/database.db
   - /path/to/Jarvis/jarvis/backend/runtime/audio/input
   
   Benefits:
   - Works in Docker, CI/CD, different machines
   - No relative path confusion
   - Validation built in (check paths exist)
   - Easy to change structure globally
   
   Prevents: "Works on my machine", deployment failures, path bugs

=================================================================================
TECHNICAL ARCHITECTURE
=================================================================================

Component Interactions:

┌─────────────────────────────────────────────────────────────────┐
│                        HTTP Request Arrives                      │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│              RequestIDMiddleware (Middleware)                    │
│  - Extract/generate request_id from headers                     │
│  - Store in context for request lifetime                        │
│  - Initialize latency tracking for this request                 │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Route Handler Begins                          │
│  - get_contextual_logger() → logs include request_id            │
│  - get_request_id() → access request_id anywhere               │
│  - get_runtime_paths() → access file paths                     │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│              Health Manager (Status Check)                       │
│  - Check if required services are healthy                       │
│  - Return 503 if unhealthy (don't process)                     │
│  - Return 429 if overloaded (rate limit)                       │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│            Latency Tracking (Measure Time)                       │
│  - async with track_latency_async("STT", logger):              │
│    - Start timer                                                 │
│    - Run operation                                               │
│    - Stop timer                                                  │
│    - Log latency                                                 │
│    - Add to per-request summary                                 │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│              Business Logic (STT, LLM, TTS, etc.)               │
│  - Use validated paths from RuntimePaths                        │
│  - Update health manager with actual status                    │
│  - Handle failures gracefully                                  │
└─────────────────────────────────────────────────────────────────┘
                                  │
                    ┌─────────────┴──────────────┐
                    │                            │
                    ▼                            ▼
         ┌──────────────────┐    ┌──────────────────────────┐
         │   Success Path   │    │    Exception Path        │
         └──────────────────┘    └──────────────────────────┘
                 │                            │
                 ▼                            ▼
         ┌──────────────────┐    ┌──────────────────────────┐
         │  Return Result   │    │  ErrorFactory.xxx()      │
         │  + request_id    │    │  - Error code            │
         │  + latencies     │    │  - Stage                 │
         └──────────────────┘    │  - HTTP status           │
                 │                │  - request_id           │
                 │                │  - retry_after          │
                 │                └──────────────────────────┘
                 │                            │
                 └─────────────┬──────────────┘
                               │
                               ▼
         ┌──────────────────────────────────────────────┐
         │      Middleware Cleanup                       │
         │  - Log latency summary                       │
         │  - Add request_id to response headers        │
         │  - Clear latency context                     │
         └──────────────────────────────────────────────┘
                               │
                               ▼
         ┌──────────────────────────────────────────────┐
         │      Response Returned to Client              │
         │  - HTTP status code                          │
         │  - Error or result payload                   │
         │  - x-request-id header                       │
         └──────────────────────────────────────────────┘

=================================================================================
USAGE EXAMPLES
=================================================================================

Example 1: Simple STT Service

```python
from app.api.middleware import get_request_id, get_contextual_logger
from app.core.health_manager import get_health_manager
from app.utils.latency_tracker import track_latency_async
from app.schemas.error_schema import ErrorFactory
from app.core.paths import get_runtime_paths

logger = get_contextual_logger(__name__)

@router.post("/transcribe")
async def transcribe(audio: UploadFile):
    request_id = get_request_id()
    health = get_health_manager()
    paths = get_runtime_paths()
    
    # Check service health
    whisper_status = health.get_service_health("whisper")
    if whisper_status.status == HealthStatus.UNHEALTHY:
        error = ErrorFactory.stt_unavailable(request_id)
        raise error.to_http_exception()
    
    # Read and validate audio
    audio_data = await audio.read()
    if not audio_data:
        error = ErrorFactory.stt_no_audio(request_id)
        raise error.to_http_exception()
    
    # Transcribe with latency tracking
    try:
        async with track_latency_async("STT transcription", logger):
            # Get validated Whisper paths
            binary = paths.get_whisper_binary()
            model = paths.get_whisper_model()
            
            # Run transcription
            result = await run_whisper(binary, model, audio_data)
        
        # Mark healthy
        health.set_healthy("whisper", "Transcription successful")
        
        return {
            "transcription": result,
            "request_id": request_id
        }
    
    except TimeoutError:
        health.set_unhealthy("whisper", "Operation timed out")
        error = ErrorFactory.stt_timeout(request_id, 30)
        raise error.to_http_exception()
    
    except Exception as e:
        health.set_unhealthy("whisper", str(e))
        error = ErrorFactory.internal_error(request_id, type(e).__name__)
        logger.error(f"Unexpected error: {e}")
        raise error.to_http_exception()
```

Example 2: Startup with Lifecycle Manager

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    paths = get_runtime_paths()  # Initialize paths first
    lifecycle = get_lifecycle_manager()
    health = get_health_manager()
    
    # Register startup phases
    lifecycle.register_startup_phase("Initialize Whisper", init_whisper)
    lifecycle.register_startup_phase("Initialize Ollama", init_ollama)
    lifecycle.register_startup_phase("Validate Paths", validate_paths)
    
    # Run startup
    success = await lifecycle.run_startup()
    
    if success:
        logger.info("Startup successful")
    else:
        logger.error("Startup failed partially:")
        for phase, result in lifecycle.get_startup_results().items():
            if not result.success:
                logger.error(f"  {phase}: {result.message}")
    
    logger.info(lifecycle.get_startup_summary())
    
    yield
    
    # Shutdown
    await lifecycle.run_shutdown()
```

=================================================================================
DEBUGGING WITH THESE SYSTEMS
=================================================================================

Scenario 1: "User reports STT is slow"

1. Check latencies in logs:
   grep "STT_transcription:" logs/jarvis.log | tail -20
   
   See: STT takes 5s, but should be 1-2s
   
2. Check health manager:
   Check if STT marked as DEGRADED with high latency
   
3. Check request IDs:
   grep "req-specific-id" logs/ → see full request flow
   
4. Drill down:
   Is it the Whisper binary? Check paths/binary version
   Is it the Model? Check model size, try smaller model
   Is it the audio? Check audio duration

Scenario 2: "Getting 500 errors"

1. Check error response:
   See error_code, stage, details fields in response
   
2. Look up error in logs using request_id:
   grep "req-abc123" logs/jarvis.log
   
3. See full context:
   What operation failed?
   What was the exact error?
   When did it fail?
   What were latencies?

Scenario 3: "Performance degradation over time"

1. Track latency percentiles:
   Parse logs, extract all latency numbers
   Calculate 50th, 95th, 99th percentiles
   
   Before: P95 = 2.0s
   After: P95 = 3.5s
   
   Identify what changed!

Scenario 4: "Debugging concurrent requests"

Without request IDs, logs are chaos:
   [app] STT started
   [app] LLM response (2s)
   [app] STT completed
   [app] STT started
   [app] LLM response (3s)
   [app] STT completed
   
   What? Which STT? Which LLM?

With request IDs, it's clear:
   [req-1] STT started
   [req-2] STT started
   [req-1] STT completed (1.2s)
   [req-1] LLM finished (2.0s)
   [req-2] STT completed (1.1s)
   [req-2] LLM finished (2.1s)
   
   Easy to trace each request!

=================================================================================
DESIGN PRINCIPLES EMBODIED
=================================================================================

1. FAIL FAST
   - Validate at startup, not runtime
   - Lifecycle manager checks dependencies
   - Paths validated before use
   
2. OBSERVE EVERYTHING
   - Health tracking for all services
   - Request IDs for tracing
   - Latencies for performance
   - Detailed errors for debugging
   
3. SEPARATE CONCERNS
   - Each system has one job
   - No duplicated logic
   - Singleton patterns prevent conflicts
   - Middleware/decorators for cleanliness
   
4. PRODUCTION-READY
   - All systems production patterns
   - Error handling at every stage
   - Graceful degradation
   - Observable and debuggable

=================================================================================
WHAT COMES NEXT
=================================================================================

These 6 systems are FOUNDATION, not end goal.

Next phase (Module 3): Advanced AI Features
- Ollama integration (LLM inference)
- Tool calling system
- Memory/RAG systems (Chroma + embeddings)
- Agent frameworks
- Multi-turn conversations

But: Built ON TOP of this operational foundation.

This foundation ensures:
- Ollama problems are visible (health manager)
- Tool call latencies tracked (latency system)
- Memory service errors handled properly (error schemas)
- Agent lifecycle managed correctly (lifecycle manager)
- Every AI operation traceable (request IDs)

Without this foundation: Flying blind in production.
With this foundation: Can debug anything, optimize everything.

=================================================================================
PRODUCTION CHECKLIST
=================================================================================

Before deploying to production:

□ All 6 systems integrated into main.py
□ Endpoints use ErrorFactory for all errors
□ Health manager updated by all services
□ Latency tracking on all long operations
□ Request IDs logged throughout
□ Startup/shutdown phases defined
□ All paths validated at startup
□ Error responses tested (correct HTTP codes, valid JSON)
□ Logging includes request IDs naturally
□ Performance budgets defined (latency thresholds)
□ Documentation updated with error codes
□ Monitoring/alerting on health status
□ Logs aggregated and searchable by request_id

=================================================================================
CODE QUALITY METRICS
=================================================================================

✅ All code follows educational comment standard
✅ All systems use docstrings explaining WHY they exist
✅ All patterns are production-proven (AWS, Google, Netflix use them)
✅ All systems independently testable
✅ All systems loosely coupled (no hard dependencies)
✅ All systems use singleton pattern correctly
✅ All error messages actionable
✅ All latencies measured in milliseconds (high precision)
✅ All paths absolute (no relative path issues)
✅ All startup/shutdown reversible

=================================================================================
FILES CREATED
=================================================================================

1. app/core/health_manager.py (350 lines)
   - HealthStatus enum
   - ServiceHealth dataclass
   - HealthManager class with full implementation
   - Singleton pattern with get_health_manager()

2. app/core/lifecycle.py (300 lines)
   - StartupResult dataclass
   - ApplicationLifecycleManager class
   - Async/sync handler support
   - Startup/shutdown orchestration
   - Singleton pattern with get_lifecycle_manager()

3. app/api/middleware.py (250 lines)
   - RequestIDMiddleware class
   - ContextVar-based request_id storage
   - ContextualLogger for automatic request_id inclusion
   - Functions: get_request_id(), get_contextual_logger()

4. app/utils/latency_tracker.py (400 lines)
   - OperationLatency dataclass
   - RequestLatencies dataclass
   - LatencyTracker singleton
   - Context managers (async & sync): track_latency_async(), track_latency()
   - Decorator: @latency_tracked()
   - LatencyBudget class for thresholds

5. app/schemas/error_schema.py (450 lines)
   - ErrorCode enum (all possible error codes)
   - PipelineStage enum (all pipeline stages)
   - ErrorDetail dataclass
   - ErrorFactory with helper methods
   - HTTP status code reference

6. app/core/paths.py (400 lines)
   - RuntimePaths dataclass
   - All path getters (Whisper, Ollama, logs, temp, etc.)
   - Path validation and creation
   - Singleton pattern with get_runtime_paths()

7. OPERATIONAL_SYSTEMS_INTEGRATION.md (integration guide)

8. This document (PHASE_2_COMPLETION.md)

=================================================================================
CONCLUSION
=================================================================================

Backend now has production-grade operational infrastructure:
- Can observe any problem via request traces
- Can debug any failure via detailed error messages
- Can optimize performance via latency tracking
- Can ensure correctness via health monitoring
- Can manage complexity via lifecycle orchestration
- Can deploy anywhere via path centralization

This is the foundation that separates:
- "Working code" from "production code"
- "Good luck debugging" from "here's exactly what happened"
- "Crossing fingers" from "observability everywhere"

Next phase: Advanced AI features built on top of this solid foundation.
"""
