"""
Structured Error Responses: Return consistent, helpful error information.

WHY THIS EXISTS:
  When something fails, clients need to know:
  1. WHAT failed? (which service: STT, LLM, TTS?)
  2. WHY did it fail? (no audio input, LLM offline, etc.)
  3. CAN IT BE RETRIED? (temporary issue or permanent?)
  4. REQUEST ID - for debugging
  
  BAD (generic error):
    HTTP 500 Internal Server Error
    → Client has no idea what happened
    → Support can't help without logs
    → Can't tell if it's worth retrying
  
  GOOD (structured error):
    HTTP 503 Service Unavailable
    {
      "request_id": "req-123",
      "error_code": "STT_SERVICE_UNAVAILABLE",
      "message": "Speech-to-text service offline",
      "stage": "transcription",
      "retry_after": 30,
      "details": "Whisper binary not found at /path/to/binary"
    }
    → Client knows exactly what happened
    → Can retry intelligently (or not if permanently broken)
    → Support can use request_id to find logs

PHILOSOPHY:
  Errors should tell a story:
  1. Where in pipeline did it fail? (stage)
  2. Why specifically? (error_code, message)
  3. Is it recoverable? (retriable, retry_after)
  4. What's the root cause? (details)
  5. How do I correlate with logs? (request_id)

PRODUCTION INSIGHT:
  This follows HTTP and REST best practices:
  - Use appropriate HTTP status codes (400, 403, 500, 503, etc.)
  - Include request IDs for debugging
  - Distinguish between client errors (400s) and server errors (500s)
  - Provide structured error details that clients can parse
"""

from typing import Optional, Dict, Any
from enum import Enum
from dataclasses import dataclass, asdict
from datetime import datetime
from fastapi import HTTPException, status


class ErrorCode(str, Enum):
    """
    All possible error codes in the application.
    
    WHY ENUM:
      Enums prevent typos. Instead of "STT_sErvice_unavailable" (oops),
      you get auto-complete: ErrorCode.STT_SERVICE_UNAVAILABLE
      
    NAMING:
      {SERVICE}_{PROBLEM}
      Examples:
      - STT_SERVICE_UNAVAILABLE: Whisper binary/model missing
      - STT_NO_AUDIO_INPUT: No audio detected
      - STT_DECODE_ERROR: Audio not WAV/MP3/etc.
      - LLM_SERVICE_UNAVAILABLE: Ollama not responding
      - LLM_TIMEOUT: Model taking too long
      - TTS_SERVICE_UNAVAILABLE: TTS engine offline
      - VALIDATION_ERROR: Input validation failed
    """
    
    # STT Errors
    STT_SERVICE_UNAVAILABLE = "stt_service_unavailable"
    STT_NO_AUDIO_INPUT = "stt_no_audio_input"
    STT_DECODE_ERROR = "stt_decode_error"
    STT_TIMEOUT = "stt_timeout"
    
    # LLM Errors
    LLM_SERVICE_UNAVAILABLE = "llm_service_unavailable"
    LLM_TIMEOUT = "llm_timeout"
    LLM_OVERLOADED = "llm_overloaded"
    LLM_INVALID_PROMPT = "llm_invalid_prompt"
    
    # TTS Errors
    TTS_SERVICE_UNAVAILABLE = "tts_service_unavailable"
    TTS_TIMEOUT = "tts_timeout"
    TTS_INVALID_TEXT = "tts_invalid_text"
    
    # General Errors
    VALIDATION_ERROR = "validation_error"
    AUTHENTICATION_ERROR = "authentication_error"
    PERMISSION_ERROR = "permission_error"
    NOT_FOUND = "not_found"
    INTERNAL_SERVER_ERROR = "internal_server_error"


class PipelineStage(str, Enum):
    """
    Stages in the voice assistant pipeline.
    
    FLOW:
      audio_input → transcription (STT)
                 → language_model (LLM)
                 → text_synthesis (TTS)
                 → audio_output
    """
    AUDIO_INPUT = "audio_input"
    TRANSCRIPTION = "transcription"  # STT
    LANGUAGE_MODEL = "language_model"  # LLM
    TEXT_SYNTHESIS = "text_synthesis"  # TTS
    AUDIO_OUTPUT = "audio_output"
    OTHER = "other"


@dataclass
class ErrorDetail:
    """
    Structured error response.
    
    All fields are optional except request_id and message,
    allowing flexible error reporting.
    """
    request_id: str
    error_code: str
    message: str
    stage: Optional[PipelineStage] = None
    http_status: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    details: Optional[str] = None
    retry_after: Optional[int] = None  # Seconds before retry
    recoverable: Optional[bool] = None
    timestamp: Optional[str] = None
    
    def __post_init__(self):
        """Set timestamp if not provided."""
        if self.timestamp is None:
            self.timestamp = datetime.utcnow().isoformat()
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict for JSON response."""
        return {
            k: v for k, v in asdict(self).items()
            if v is not None
        }
    
    def to_http_exception(self) -> HTTPException:
        """
        Convert to FastAPI HTTPException for raising.
        
        EXAMPLE:
            error = ErrorDetail(
                request_id="req-123",
                error_code=ErrorCode.STT_SERVICE_UNAVAILABLE,
                message="Whisper binary not found",
                stage=PipelineStage.TRANSCRIPTION,
                http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
                details="Path: /path/to/whisper/binary - File not found"
            )
            raise error.to_http_exception()
        """
        return HTTPException(
            status_code=self.http_status,
            detail=self.to_dict()
        )


class ErrorFactory:
    """
    Factory for creating standard error responses.
    
    PATTERN:
      Instead of creating ErrorDetail manually everywhere,
      use ErrorFactory.stt_unavailable(...) to ensure consistency.
    
    WHY FACTORY:
      - Ensures consistent error structure
      - Reduces boilerplate
      - Makes it easy to update error handling globally
    """
    
    @staticmethod
    def stt_unavailable(
        request_id: str,
        details: str = "Speech-to-text service unavailable",
        retry_after: int = 30
    ) -> ErrorDetail:
        """STT service is offline."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.STT_SERVICE_UNAVAILABLE,
            message="Speech-to-text service is unavailable",
            stage=PipelineStage.TRANSCRIPTION,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            details=details,
            retry_after=retry_after
        )
    
    @staticmethod
    def stt_no_audio(request_id: str) -> ErrorDetail:
        """No audio input detected."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.STT_NO_AUDIO_INPUT,
            message="No audio input detected",
            stage=PipelineStage.AUDIO_INPUT,
            http_status=status.HTTP_400_BAD_REQUEST,
            details="Please provide audio data in the request"
        )
    
    @staticmethod
    def stt_decode_error(request_id: str, audio_format: str) -> ErrorDetail:
        """Can't decode audio format."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.STT_DECODE_ERROR,
            message=f"Cannot decode audio format: {audio_format}",
            stage=PipelineStage.AUDIO_INPUT,
            http_status=status.HTTP_400_BAD_REQUEST,
            details="Supported formats: WAV, MP3, FLAC, OGG"
        )
    
    @staticmethod
    def stt_timeout(request_id: str, timeout_seconds: int) -> ErrorDetail:
        """STT took too long."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.STT_TIMEOUT,
            message=f"Speech-to-text timed out after {timeout_seconds}s",
            stage=PipelineStage.TRANSCRIPTION,
            http_status=status.HTTP_504_GATEWAY_TIMEOUT,
            details="Audio file may be too long or Whisper service is slow"
        )
    
    @staticmethod
    def llm_unavailable(request_id: str, model_name: str = "Ollama") -> ErrorDetail:
        """LLM service is offline."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.LLM_SERVICE_UNAVAILABLE,
            message=f"Language model service ({model_name}) is unavailable",
            stage=PipelineStage.LANGUAGE_MODEL,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            details="LLM service is not responding",
            retry_after=30
        )
    
    @staticmethod
    def llm_timeout(request_id: str, timeout_seconds: int) -> ErrorDetail:
        """LLM took too long."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.LLM_TIMEOUT,
            message=f"Language model response timed out after {timeout_seconds}s",
            stage=PipelineStage.LANGUAGE_MODEL,
            http_status=status.HTTP_504_GATEWAY_TIMEOUT,
            details="Model may be slow or server overloaded"
        )
    
    @staticmethod
    def llm_overloaded(request_id: str) -> ErrorDetail:
        """LLM queue is full."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.LLM_OVERLOADED,
            message="Language model service is overloaded",
            stage=PipelineStage.LANGUAGE_MODEL,
            http_status=status.HTTP_429_TOO_MANY_REQUESTS,
            details="Server is processing too many requests. Try again in a few seconds.",
            retry_after=5
        )
    
    @staticmethod
    def tts_unavailable(request_id: str) -> ErrorDetail:
        """TTS service is offline."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.TTS_SERVICE_UNAVAILABLE,
            message="Text-to-speech service is unavailable",
            stage=PipelineStage.TEXT_SYNTHESIS,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            details="TTS engine is not responding",
            retry_after=30
        )
    
    @staticmethod
    def validation_error(request_id: str, field: str, reason: str) -> ErrorDetail:
        """Validation failed."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.VALIDATION_ERROR,
            message=f"Validation error in '{field}'",
            http_status=status.HTTP_400_BAD_REQUEST,
            details=reason
        )
    
    @staticmethod
    def internal_error(request_id: str, error_type: str = "Unknown") -> ErrorDetail:
        """Unexpected error."""
        return ErrorDetail(
            request_id=request_id,
            error_code=ErrorCode.INTERNAL_SERVER_ERROR,
            message="Internal server error",
            http_status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            details=f"An unexpected error occurred: {error_type}"
        )


# HTTP Status Code Mapping
# REFERENCE FOR HTTP STATUS CODES:
# 200-299: Success
#   200: OK - Request succeeded
#   201: Created - Resource created
#
# 300-399: Redirection
#   301: Moved Permanently - Resource at different URL
#
# 400-499: Client Error (client's fault)
#   400: Bad Request - Malformed request
#   401: Unauthorized - Authentication required
#   403: Forbidden - User can't access this
#   404: Not Found - Resource doesn't exist
#   429: Too Many Requests - Rate limited
#
# 500-599: Server Error (server's fault)
#   500: Internal Server Error - Unexpected error
#   503: Service Unavailable - Service down/overloaded
#   504: Gateway Timeout - Request took too long
