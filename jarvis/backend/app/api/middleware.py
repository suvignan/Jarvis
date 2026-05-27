"""
Request ID Middleware: Add request tracing to all requests.

WHY THIS EXISTS:
  When 10 requests are processing simultaneously, logs become a mess:
  
  [app] STT started
  [app] STT completed
  [app] STT started               ← Which STT? Started which one?
  [app] LLM response 3.2s
  [app] STT completed
  [app] LLM response 2.8s
  
  With request IDs:
  
  [req-123] STT started
  [req-456] STT started
  [req-123] STT completed (1.2s)
  [req-123] LLM response (2.8s)
  [req-456] STT completed (1.1s)
  [req-456] LLM response (3.0s)
  
  Now you can trace ONE request end-to-end.

PHILOSOPHY:
  Every request gets a unique ID. Add it to context so loggers can include it
  automatically. This is standard practice in production systems (AWS, Google, etc.).

HOW IT WORKS:
  1. Middleware intercepts every request
  2. Generates unique request_id (or uses x-request-id header)
  3. Stores it in context/thread-local storage
  4. Logger reads from context
  5. Logs automatically include request_id
  6. You can now grep for "req-123" and see the entire request flow
"""

import uuid
import logging
import threading
import time
import asyncio
from collections import defaultdict
from starlette.responses import JSONResponse
from typing import Callable
from contextvars import ContextVar
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

# Context variable for storing request_id in async context
request_id_context: ContextVar[str] = ContextVar("request_id", default="")


def get_request_id() -> str:
    """
    Get current request ID from context.
    
    Use this in any code that wants to access the current request_id.
    """
    return request_id_context.get()


class RequestIDMiddleware(BaseHTTPMiddleware):
    """
    Middleware that adds unique request IDs to all requests.
    
    WHY MIDDLEWARE:
      Middleware intercepts ALL requests before they reach routes.
      This ensures every request gets an ID, without adding code to each route.
    
    HOW TO USE:
      app.add_middleware(RequestIDMiddleware)
      
      In your code:
        request_id = get_request_id()
    
    EDUCATIONAL NOTE:
      This middleware demonstrates a production pattern used by:
      - AWS API Gateway (adds request IDs)
      - Google Cloud Load Balancer (traces requests)
      - Datadog/New Relic (request correlation)
      - Netflix/Uber (distributed tracing)
    """
    
    # Simple runtime counters (debug-only, reversible)
    _active_turns = 0
    _active_lock = threading.Lock()
    _request_meta = defaultdict(dict)

    async def dispatch(
      self,
      request: Request,
      call_next: Callable,
    ) -> Response:
        """
        Intercept request, add request_id, then process.
        """
        # Try to get request_id from headers
        # If client sent x-request-id, use it (useful for tracing across systems)
        # Otherwise generate a new one
        request_id = request.headers.get(
            "x-request-id",
            f"req-{uuid.uuid4().hex[:12]}"
        )
        
        # Store in context so loggers can access it
        request_id_context.set(request_id)

        logger = logging.getLogger(__name__)

        # Track active turns and simple per-request meta
        with self._active_lock:
          type(self)._active_turns += 1
          self._request_meta[request_id]["start_time"] = time.time()
          self._request_meta[request_id]["stage"] = "started"
          active = type(self)._active_turns

        # Temporary protection: reject overlapping turns to keep runtime stable
        if active > 1:
          logger.warning("[RUNTIME_PROTECT] rejecting overlapping turn request_id=%s active=%d", request_id, active)
          with self._active_lock:
            type(self)._active_turns = max(0, type(self)._active_turns - 1)
            self._request_meta[request_id]["end_time"] = time.time()
            self._request_meta[request_id]["stage"] = "rejected_overlap"
          return JSONResponse({"success": False, "error": "server_busy", "request_id": request_id}, status_code=429)

        # Log runtime snapshot at request start
        try:
          tasks = len(asyncio.all_tasks())
        except Exception:
          tasks = -1
        threads = threading.active_count()
        logger.info("[RUNTIME] request_start request_id=%s threads=%d asyncio_tasks=%d active_turns=%d", request_id, threads, tasks, active)

        # Start a per-request watchdog to detect stalls (debug-only)
        WATCHDOG_THRESHOLD = 15.0  # seconds
        watchdog_task = None
        try:
          watchdog_task = asyncio.create_task(self._watchdog(request_id, WATCHDOG_THRESHOLD))
        except Exception:
          watchdog_task = None

        try:
          # Process the request
          response = await call_next(request)
          # Add request_id to response headers for correlation
          response.headers["x-request-id"] = request_id
          # Log response creation
          try:
            resp_type = type(response).__name__
          except Exception:
            resp_type = "Response"
          logger.info("[REQUEST] response_created request_id=%s type=%s status=%s", request_id, resp_type, getattr(response, 'status_code', 'unknown'))
          return response
        finally:
          # cancel watchdog if still running
          try:
            if watchdog_task and not watchdog_task.done():
              watchdog_task.cancel()
          except Exception:
            pass
          # finalize counters and clear metadata
          with self._active_lock:
            type(self)._active_turns = max(0, type(self)._active_turns - 1)
            self._request_meta[request_id]["end_time"] = time.time()
            if "stage" not in self._request_meta[request_id] or self._request_meta[request_id]["stage"] == "started":
              self._request_meta[request_id]["stage"] = "completed"
          try:
            request_id_context.set("")
          except Exception:
            pass
          # Log request end and runtime snapshot
          try:
            tasks_end = len(asyncio.all_tasks())
          except Exception:
            tasks_end = -1
          threads_end = threading.active_count()
          logger.info("[RUNTIME] request_end request_id=%s threads=%d asyncio_tasks=%d active_turns=%d", request_id, threads_end, tasks_end, type(self)._active_turns)

        async def _watchdog(self, request_id: str, threshold: float) -> None:
          """Watchdog coroutine: if request stalls longer than threshold, dump task state."""
          await asyncio.sleep(threshold)
          logger = logging.getLogger(__name__)
          meta = self._request_meta.get(request_id, {})
          stage = meta.get("stage", "unknown")
          # If request already completed, nothing to do
          if stage == "completed":
            return
          # Dump watchdog warning and active task stacks
          try:
            tasks = list(asyncio.all_tasks())
          except Exception:
            tasks = []
          threads = threading.active_count()
          logger.warning("[WATCHDOG] request_stalled request_id=%s stage=%s threads=%d asyncio_tasks=%d", request_id, stage, threads, len(tasks))
          # For each task, attempt to dump stack frames (best-effort)
          for t in tasks:
            try:
              tb = []
              for f in t.get_stack(limit=10):
                tb.append("  File \"%s\", line %s, in %s" % (f.f_code.co_filename, f.f_lineno, f.f_code.co_name))
              logger.warning("[WATCHDOG] task=%s coro=%s stacks=\n%s", repr(t), getattr(t, '_coro', None), "\n".join(tb))
            except Exception:
              logger.exception("[WATCHDOG] failed to capture task stack for %s", repr(t))


class ContextualLogger(logging.LoggerAdapter):
    """
    Custom logger that automatically includes request_id in logs.
    
    EXAMPLE:
      Instead of:
        logger.info(f"[{request_id}] STT started")
      
      With ContextualLogger:
        logger.info("STT started")  # request_id added automatically
    
    HOW IT WORKS:
      LoggerAdapter wraps the standard logger. When logging, it appends
      the request_id from context automatically.
    """
    
    def process(self, msg: str, kwargs: dict) -> tuple:
        """
        Process log message to include request_id.
        
        This gets called for every log statement.
        """
        request_id = get_request_id()
        
        if request_id:
            # Add request_id to the message prefix
            msg = f"[{request_id}] {msg}"
        
        return msg, kwargs


def get_contextual_logger(name: str) -> ContextualLogger:
    """
    Get a logger that automatically includes request IDs.
    
    Use instead of logging.getLogger() for request-accessible code.
    
    Args:
        name: Logger name (usually __name__)
    
    Returns:
        ContextualLogger that automatically includes request_id
    
    EXAMPLE:
      # In your service
      logger = get_contextual_logger(__name__)
      
      logger.info("Processing request")
      # Logs as: [req-abc123] Processing request
    """
    base_logger = logging.getLogger(name)
    return ContextualLogger(base_logger, {})
