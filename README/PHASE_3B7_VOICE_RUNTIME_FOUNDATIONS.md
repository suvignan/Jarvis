# Phase 3B.7: Voice Runtime Foundations & Architecture

## Overview

Phase 3B.7 established the architectural foundation and core implementations for Jarvis's realtime voice pipeline. This phase focused on designing isolated, testable components for audio input, speech-to-text, response generation, text-to-speech, and playback coordination—all operating asynchronously with bounded resource management.

**Phase Status: ✅ Complete**

All foundational voice components are in place and integrated. Phase 3B.8 (Stabilization) built on top of these foundations to validate and harden the complete realtime loop.

---

## What Phase 3B.7 Delivered

### Architectural Decisioning

- **Asyncio-first design**: No blocking calls; all I/O is non-blocking with proper cancellation semantics
- **Bounded queues**: Fixed-size communication channels prevent unbounded memory growth
- **Type safety**: Dataclasses and enums for all pipeline contracts
- **Separation of concerns**: Audio, STT, AI, TTS, and playback are isolated packages
- **Local-only**: No cloud dependencies, no distributed infrastructure, no unnecessary abstractions

### Core Packages & Components

#### 1. **Audio Input** (`app/voice/audio_input/`)
- **LiveAudioInputCoordinator**: Manages microphone input or test simulation
- **TurnDetector**: Voice activity detection + silence threshold-based turn recognition
- **SoundDeviceMicrophoneProvider**: Low-latency real-time audio capture
- **SimulatedAudioInputProvider**: Deterministic audio simulation for testing
- **Rolling buffer**: Configurable chunk-based buffering with VAD integration
- **Event model**: `voice_detected`, `silence_detected`, `turn_ready` signals

**Key Design:**
- Async frame consumption from audio source
- Silence/speech thresholds configurable in `.env`
- Bounded internal queues prevent backpressure cascades
- Clean separation: buffer management ≠ VAD ≠ turn logic

#### 2. **STT Service** (`app/voice/stt_service.py`)
- **WhisperCppSTTService**: Local speech-to-text via Whisper.cpp
- **Streaming transcripts**: Partial updates as confidence grows
- **Fallback handling**: Graceful path for inaudible/short audio
- **No API dependencies**: Runs entirely on local GPU/CPU

**Key Design:**
- Non-blocking async transcription
- Incremental confidence updates
- Error recovery without cascading failures
- Quick restart for next utterance

#### 3. **AI Orchestration Service** (`app/ai/`)
- **AISettings + AIProvider**: Configuration-driven LLM routing
- **PromptManager**: System prompts, context building, request formatting
- **ResponseParser**: Token stream → clean text extraction
- **StreamingOrchestrator**: Token-level response streaming
- **ContextManager**: Conversation history with configurable window
- **HealthProbe**: Ollama connectivity, model availability, warmup check

**Key Design:**
- Clean provider interface for LLM routing
- Streaming parser handles partial responses
- Cancellation-aware task groups for safe cleanup
- Health checks before attempting inference
- Separation: provider API ≠ prompt building ≠ response parsing

#### 4. **TTS Service** (`app/voice/tts_service.py`)
- **PiperTTSService**: Local Onnx-based text-to-speech
- **Chunked synthesis**: Generates audio in small segments
- **Model management**: Voice model loading and caching
- **Metadata handling**: Voice config files (`.onnx.json`) required

**Key Design:**
- Non-blocking synthesis process
- Chunked output for low-latency playback startup
- Graceful fallback if voice models unavailable
- WAV generation with standard PCM output

#### 5. **Playback Coordination** (`app/voice/playback_coordinator.py`)
- **AudioPlaybackCoordinator**: Speaker output management
- **Real-time queuing**: Audio chunks queued as they arrive from TTS
- **Stop signals**: Clean shutdown on interruption
- **Volume/device management**: Configurable output device

**Key Design:**
- Non-blocking queue-based playback
- Immediate response to stop/interrupt signals
- No busy-waiting; event-driven
- Clean resource cleanup on completion

#### 6. **Interruption Controller** (`app/voice/interruption_controller.py`)
- **InterruptionController**: Detects user speech during assistant output
- **Signal propagation**: Triggers immediate playback stop and pipeline reset
- **Input monitoring**: Parallel listening during playback
- **State coordination**: Ensures clean state transitions

**Key Design:**
- Runs in parallel with playback
- Low-latency interrupt detection
- Clean cascading stop to all downstream components
- Reset pipeline to accept next user input

#### 7. **Buffering & Queues** (`app/voice/buffering/`)
- **BoundedAsyncQueue**: Fixed-size FIFO with backpressure
- **PipelineScope**: Grouped lifecycle management for coordinated startup/shutdown
- **Resource tracking**: Automatic cleanup on scope exit

**Key Design:**
- Deterministic bounds prevent unbounded growth
- Backpressure slows producers instead of dropping data
- Scope-based cleanup eliminates resource leaks
- Easy to test: no hidden global state

#### 8. **Streaming Infrastructure** (`app/voice/streaming/`)
- **ChunkedAudioStream**: Manages incremental audio generation
- **TokenStream**: Handles token-level response streaming
- **CancellationToken**: Async-safe cancellation propagation

**Key Design:**
- Uniform streaming abstraction across audio and text
- Cancellation tokens propagate cleanly through the pipeline
- No blocking joins or polling

#### 9. **Observability** (`app/voice/observability/`)
- **PipelineLogger**: Structured logging for each stage
- **HealthMonitor**: Runtime metrics collection
- **EventRecorder**: Performance event tracking (optional hooks)

**Key Design:**
- Non-intrusive observer pattern
- No-op by default; cheap to leave in production
- Helps diagnose latency and resource issues
- Easy to wire into external monitoring systems

---

## Architecture Diagram

```
┌──────────────────────────────────────────────────────────────┐
│          Realtime Conversational Pipeline (Phase 3B.7)       │
└──────────────────────────────────────────────────────────────┘

                       ┌─────────────────────┐
                       │   PipelineScope     │
                       │  (Unified Lifetime) │
                       └─────────────────────┘
                              │
                ┌─────────────┼─────────────┐
                │             │             │
         ┌──────▼────┐   ┌────▼─────┐ ┌──▼──────┐
         │   Audio   │   │   STT    │ │   AI    │
         │   Input   │   │ (Local)  │ │ (Ollama)│
         └──────┬────┘   └────┬─────┘ └──┬──────┘
                │             │          │
         Turn   │             │          │
         Ready  │      Transcript        │
         Event  │         Stream     Response
                ▼             ▼          ▼
         ┌──────────────────────────────────┐
         │  LiveConversationRuntime         │
         │  (Main Orchestrator)             │
         └──────────────────────────────────┘
                    │
         ┌──────────┴──────────┐
         │                     │
    ┌────▼─────┐        ┌─────▼──────┐
    │ Playback │        │ Interrupt. │
    │ (Speaker)│        │ Controller │
    └────┬─────┘        └─────┬──────┘
         │                     │
         │  TTS    Detected    │
         │  (Piper) Speech     │
         │                     │
         └─────────┬───────────┘
                   │
        [User hears response / Can interrupt]
```

---

## Design Principles

### 1. **Bounded Resources**
- Every queue has a maximum size
- Backpressure (blocking) instead of dropping data
- Memory usage is deterministic and predictable

### 2. **Async-First**
- No synchronous blocking calls in the pipeline
- CancellationToken-based cleanup
- Safe to run multiple pipelines without thread overhead

### 3. **Type Safety**
- All pipeline contracts use typed dataclasses/enums
- Clear interfaces between components
- IDE autocompletion and static analysis work well

### 4. **Testability**
- SimulatedAudioInputProvider for deterministic testing
- Each component can be tested in isolation
- No hardcoded dependencies; everything is injectable

### 5. **Separation of Concerns**
- Audio input (buffering, VAD) ≠ turn detection logic
- STT transcription ≠ response parsing
- TTS synthesis ≠ playback coordination
- Easy to swap implementations (e.g., different STT engine)

### 6. **Local-Only**
- No cloud APIs required for core loop
- Runs entirely on local machine (GPU optional)
- No distributed systems complexity

---

## Implementation Organization

### File Structure

```
jarvis/backend/app/voice/
├── __init__.py
├── live_conversation_runtime.py      # Main orchestrator
├── interruption_controller.py         # Interrupt detection & propagation
├── playback_coordinator.py            # Speaker output management
├── stt_service.py                     # Whisper speech-to-text
├── tts_service.py                     # Piper text-to-speech
│
├── audio_input/                       # Microphone input & turn detection
│   ├── __init__.py
│   ├── live_input_coordinator.py
│   ├── turn_detector.py
│   ├── audio_providers.py
│   └── ...
│
├── buffering/                         # Queues and bounded buffers
│   ├── __init__.py
│   ├── queue.py                       # BoundedAsyncQueue
│   └── pipeline_scope.py              # Lifecycle management
│
├── streaming/                         # Streaming abstractions
│   ├── __init__.py
│   ├── chunked_stream.py
│   ├── token_stream.py
│   └── cancellation.py
│
└── observability/                     # Logging & monitoring hooks
    ├── __init__.py
    ├── logger.py
    └── health_monitor.py
```

### Key Classes & Interfaces

#### **PipelineScope (Context Manager)**
```python
async with PipelineScope() as scope:
    runtime = LiveConversationRuntime(scope)
    await runtime.run()
    # Automatic cleanup on exit
```

#### **BoundedAsyncQueue**
```python
queue = BoundedAsyncQueue(maxsize=256)
await queue.put(item)  # Blocks if full
item = await queue.get()  # Blocks if empty
```

#### **LiveConversationRuntime (Main Loop)**
```python
runtime = LiveConversationRuntime(scope)
# Handles: input → STT → AI → TTS → playback → interruption → repeat
await runtime.run()
```

#### **CancellationToken**
```python
token = CancellationToken()
# Can be awaited, passed through components
await token.cancelled()  # Wait for cancel signal
```

---

## Health & Startup Checks

Phase 3B.7 integrated startup health verification:

### Pre-Runtime Health Probe

1. **Ollama Connectivity**: HTTP GET → `/api/tags` returns model list
2. **Model Availability**: Requested model appears in Ollama's installed list
3. **Warmup Inference**: Simple prompt → confirm response generation works
4. **STT Readiness**: Whisper.cpp binary locatable and executable
5. **TTS Readiness**: Piper binary and voice models present

If any check fails, startup is aborted with clear error messaging.

---

## Testing Infrastructure

Phase 3B.7 established:

- **SimulatedAudioInputProvider**: Deterministic turn patterns for unit testing
- **Unit tests** for each component (provider, parser, orchestrator, stream helpers)
- **Integration tests** for bounded queue backpressure behavior
- **Startup test suite** for health probe validation

---

## Key Achievements

| Goal | Result |
|------|--------|
| Async-first pipeline | ✅ All I/O non-blocking with CancellationToken cleanup |
| Bounded memory | ✅ BoundedAsyncQueue enforces backpressure on all channels |
| Type-safe contracts | ✅ Dataclasses and enums for all pipeline messages |
| Local-only | ✅ No cloud APIs; Ollama, Whisper.cpp, Piper all run locally |
| Testable | ✅ SimulatedAudioInputProvider enables deterministic testing |
| Isolated components | ✅ Audio/STT/AI/TTS/playback/interrupt are separate packages |
| Clean startup/shutdown | ✅ PipelineScope manages lifecycle automatically |
| Observable | ✅ Structured logging and optional health monitoring built-in |

---

## Foundation for Phase 3B.8

Phase 3B.8 (Stabilization) uses Phase 3B.7's foundation to:
- Validate all components work end-to-end
- Stress-test queue bounds and lifecycle cleanup
- Debug latency and performance characteristics
- Ensure robust handling of edge cases (rapid interrupts, silence, long responses)
- Document gotchas and tuning parameters

---

## Known Assumptions

- **Asyncio event loop** available at runtime
- **Ollama server** must be running before pipeline startup
- **Microphone** or simulation provider configured
- **Disk space** for voice models and temporary audio files
- **Python 3.9+** with required dependencies installed

---

## Integration Checklist

Phase 3B.7 completed:

- [x] Audio input pipeline (buffering, VAD, turn detection)
- [x] BoundedAsyncQueue for backpressure
- [x] PipelineScope for lifecycle management
- [x] STT integration (Whisper.cpp)
- [x] AI orchestration service (Ollama provider)
- [x] TTS integration (Piper)
- [x] Playback coordination
- [x] Interruption controller
- [x] CancellationToken propagation
- [x] Health probe on startup
- [x] SimulatedAudioInputProvider for testing
- [x] Structured observability hooks
- [x] Type-safe contracts throughout

---

## What Phase 3B.8 Builds On

Phase 3B.8 (Stabilization) takes these Phase 3B.7 foundations and:
1. **Validates** end-to-end with deterministic and live inputs
2. **Hardens** by stress-testing queues, timeouts, and edge cases
3. **Debugs** latency, resource leaks, and failure modes
4. **Documents** setup, troubleshooting, and tuning
5. **Stabilizes** the complete realtime loop for production readiness

---

## References

- **Phase 3B.8 Companion**: [PHASE_3B8_REALTIME_RUNTIME_GUIDE.md](PHASE_3B8_REALTIME_RUNTIME_GUIDE.md) — Validation and stabilization built on Phase 3B.7 foundations
- **AI Orchestration**: Handled by Phase 2 hardening; integrated into this pipeline
- **Voice Component Code**: `jarvis/backend/app/voice/` directory
- **Tests**: `jarvis/backend/tests/` — Unit and integration test coverage

---

## Summary

Phase 3B.7 delivered a well-architected, type-safe, asyncio-based voice pipeline foundation with bounded resource management, clean component isolation, and built-in testability. All core infrastructure (audio input, STT, AI, TTS, playback, interruption, lifecycle) is in place and integrated. Phase 3B.8 (Stabilization) focuses on validating these foundations work reliably under real-world conditions (live microphone input, varied timing, edge cases) before frontend integration.

**Status: ✅ Complete — Ready for Phase 3B.8 stabilization validation.**
