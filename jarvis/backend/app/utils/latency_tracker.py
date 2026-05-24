"""
Latency Tracking System: Measure how long each operation takes.

WHY THIS EXISTS:
  A production voice assistant needs to feel responsive:
  
  BAD (no visibility):
    Request sent → Silent for 5 seconds → Response appears
    User thinks app crashed. Is it STT? LLM? TTS? No idea.
  
  GOOD (with latency tracking):
    [req-123] STT: 1.2s
    [req-123] LLM: 2.8s
    [req-123] TTS: 0.9s
    [req-123] Total: 4.9s
    
    User sees ~5s response time. You know exactly where time went.
    STT is normal. LLM is slightly slow (maybe Ollama overloaded). 
    TTS is fast. You can optimize LLM.

PHILOSOPHY:
  Latency tracking should be:
  - INVISIBLE: Wrap code without modifying business logic
  - AUTOMATIC: Include in logs without manual post-processing
  - MINIMAL: Negligible overhead
  - REQUEST-SCOPED: Track latencies per request (thanks to request_id middleware)

PRODUCTION INSIGHT:
  Companies like Uber, Netflix, Amazon track latency on every operation.
  They know "payment processing: 95th percentile 120ms" based on tracing millions
  of requests. This system gives you the same capability (on smaller scale).
"""

import time
import logging
from contextlib import asynccontextmanager, contextmanager
from typing import Dict, Optional, List
from dataclasses import dataclass, field
from contextvars import ContextVar
from functools import wraps
from datetime import datetime

# Context variable for latency tracking
latency_context: ContextVar[Dict[str, float]] = ContextVar(
    "latency_tracking", 
    default={}
)


@dataclass
class OperationLatency:
    """Track latency for a single operation."""
    operation_name: str
    start_time: float
    end_time: Optional[float] = None
    duration_ms: float = 0.0
    
    def complete(self):
        """Mark operation as complete."""
        self.end_time = time.perf_counter()
        self.duration_ms = (self.end_time - self.start_time) * 1000
    
    def __str__(self) -> str:
        """Format for logging."""
        return f"{self.operation_name}: {self.duration_ms:.1f}ms"


@dataclass
class RequestLatencies:
    """
    Track all latencies for a single request.
    
    EXAMPLE OUTPUT:
        STT: 1200ms
        LLM: 2800ms
        TTS: 900ms
        Total: 4900ms
    """
    request_id: str
    operations: List[OperationLatency] = field(default_factory=list)
    
    def add_operation(self, operation: OperationLatency):
        """Add completed operation."""
        self.operations.append(operation)
    
    def get_total_ms(self) -> float:
        """Get total time for all operations."""
        return sum(op.duration_ms for op in self.operations)
    
    def summary(self) -> str:
        """Get formatted latency summary."""
        lines = []
        for op in self.operations:
            lines.append(f"  {op}")
        
        if self.operations:
            total = self.get_total_ms()
            lines.append(f"  Total: {total:.1f}ms")
        
        return "\n".join(lines)


class LatencyTracker:
    """
    Track operation latencies within a request.
    
    This is the SINGLETON interface - use this to track latencies.
    """
    
    _current_request_latencies: Optional[RequestLatencies] = None
    
    @classmethod
    def init_request(cls, request_id: str):
        """
        Initialize latency tracking for a request.
        
        Call this when request starts (in middleware).
        """
        cls._current_request_latencies = RequestLatencies(request_id)
    
    @classmethod
    def current_request_latencies(cls) -> Optional[RequestLatencies]:
        """Get latencies for current request."""
        return cls._current_request_latencies
    
    @classmethod
    def log_summary(cls, logger: logging.LoggerAdapter):
        """Log summary of latencies for request."""
        if cls._current_request_latencies:
            summary = cls._current_request_latencies.summary()
            if summary:
                logger.info(f"Request latencies:\n{summary}")
    
    @classmethod
    def clear(cls):
        """Clear latency tracking (call when request ends)."""
        cls._current_request_latencies = None


@asynccontextmanager
async def track_latency_async(operation_name: str, logger: Optional[logging.LoggerAdapter] = None):
    """
    Async context manager for tracking operation latency.
    
    EXAMPLE:
        async with track_latency_async("STT", logger):
            result = await stt_service.transcribe(audio)
        
        # Logs: [req-123] STT: 1234.5ms
    
    EDUCATIONAL NOTE:
        This is called a context manager. It runs code before/after your operation:
        - __aenter__: Start timer when entering 'async with' block
        - __aexit__: Stop timer when exiting block (even if error occurs)
        
        The 'as' variable gives you the operation object if you need it.
    """
    operation = OperationLatency(operation_name, time.perf_counter())
    
    try:
        yield operation
    finally:
        # Always complete timing, even if operation fails
        operation.complete()
        
        # Add to tracker
        tracker = LatencyTracker.current_request_latencies()
        if tracker:
            tracker.add_operation(operation)
        
        # Optionally log immediately
        if logger:
            logger.debug(f"{operation}")


@contextmanager
def track_latency(operation_name: str, logger: Optional[logging.LoggerAdapter] = None):
    """
    Sync context manager for tracking operation latency.
    
    Same as track_latency_async but for synchronous code.
    
    EXAMPLE:
        with track_latency("Model loading", logger):
            model = load_model("gpt-3.5")
    """
    operation = OperationLatency(operation_name, time.perf_counter())
    
    try:
        yield operation
    finally:
        operation.complete()
        
        tracker = LatencyTracker.current_request_latencies()
        if tracker:
            tracker.add_operation(operation)
        
        if logger:
            logger.debug(f"{operation}")


def latency_tracked(operation_name: str):
    """
    Decorator for tracking function latency.
    
    EXAMPLE:
        @latency_tracked("transcribe")
        async def transcribe_audio(audio_path: str) -> str:
            # Function body
            pass
        
        # Automatically tracked in latencies
    
    WHY DECORATOR:
        Decorators are Python's way of wrapping functions without modifying
        the function body. This is cleaner than wrapping every function in
        'with track_latency()' blocks.
    """
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            with track_latency(operation_name):
                return await func(*args, **kwargs)
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            with track_latency(operation_name):
                return func(*args, **kwargs)
        
        # Return appropriate wrapper based on whether function is async
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        else:
            return sync_wrapper
    
    return decorator


class LatencyBudget:
    """
    Define acceptable latency for an operation.
    
    EXAMPLE:
        budget = LatencyBudget("TTS")
        budget.warn_if_over(1000)  # Warn if over 1 second
        budget.error_if_over(3000)  # Error if over 3 seconds
        
        with track_latency("TTS", logger) as op:
            result = tts_service.synthesize(text)
        
        budget.check(op, logger)
    
    WHY THIS MATTERS:
        You want to know immediately when a service gets slow.
        "TTS taking 5 seconds?" → Can't deploy that change.
        Without budgets, you won't notice until user complains.
    """
    
    def __init__(self, operation_name: str, warn_threshold_ms: float = 1000, error_threshold_ms: float = 3000):
        """
        Initialize latency budget.
        
        Args:
            operation_name: Name of operation
            warn_threshold_ms: Log WARNING if operation exceeds this (default 1s)
            error_threshold_ms: Log ERROR if operation exceeds this (default 3s)
        """
        self.operation_name = operation_name
        self.warn_threshold_ms = warn_threshold_ms
        self.error_threshold_ms = error_threshold_ms
    
    def check(self, operation: OperationLatency, logger: logging.LoggerAdapter):
        """
        Check if operation exceeded budget.
        
        Args:
            operation: OperationLatency to check
            logger: Logger to use for warnings/errors
        """
        if operation.duration_ms > self.error_threshold_ms:
            logger.error(
                f"{operation.operation_name} exceeded error threshold: "
                f"{operation.duration_ms:.1f}ms > {self.error_threshold_ms}ms"
            )
        elif operation.duration_ms > self.warn_threshold_ms:
            logger.warning(
                f"{operation.operation_name} exceeded warn threshold: "
                f"{operation.duration_ms:.1f}ms > {self.warn_threshold_ms}ms"
            )


# Import asyncio for decorator
import asyncio
