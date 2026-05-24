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
        
        # Process the request
        response = await call_next(request)
        
        # Add request_id to response headers
        # Useful for clients to correlate their logs with server logs
        response.headers["x-request-id"] = request_id
        
        return response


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
