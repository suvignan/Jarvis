"""
Health State Manager: Track real runtime health of all services.

WHY THIS EXISTS:
  Knowing what services are actually working (not what should be working) is critical
  for production systems. A service might start successfully but become unavailable
  later. This manager tracks the real, current status of every major component.

PHILOSOPHY:
  Health != Success. A service that started fine might fail at runtime. We need
  real-time health tracking, not just "did startup work?"

EXAMPLE USE CASES:
  - User asks: "Is the backend working?"
    Response: "Yes, but STT is degraded (high latency)"
  - User asks: "Can you process voice?"
    Response: "No, Whisper binary crashed"
  - Monitoring system: "Alert on Ollama being unavailable for >30s"

IMPORTANT:
  Health state should reflect actual runtime conditions, not assumptions.
"""

from dataclasses import dataclass, asdict
from enum import Enum
from typing import Optional, Dict, Any
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class HealthStatus(str, Enum):
    """Service health status enumeration."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class ServiceHealth:
    """Health information for a single service."""
    
    status: HealthStatus
    message: str = ""
    last_check: Optional[datetime] = None
    latency_ms: Optional[float] = None
    error_count: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "status": self.status.value,
            "message": self.message,
            "last_check": self.last_check.isoformat() if self.last_check else None,
            "latency_ms": self.latency_ms,
            "error_count": self.error_count,
        }


class HealthManager:
    """
    Manages health state of all major backend services.
    
    Tracks:
      - API server health
      - Whisper.cpp STT health
      - Ollama LLM availability
      - Audio system health
      - Piper TTS availability
    
    WHY THIS IS IMPORTANT:
      Different services have different failure modes:
      - Whisper: Binary might be missing (startup) or crash (runtime)
      - Ollama: Network service (might not be running, might be unreachable)
      - Audio: Microphone might be unplugged, permissions might change
      - All need independent tracking
    
    NOT A HEALTH CHECK:
      This manager doesn't run checks. It stores results from other components
      that actively monitor themselves. It's a dashboard, not a detective.
    """
    
    def __init__(self):
        """Initialize health manager with all services unknown."""
        self._services: Dict[str, ServiceHealth] = {
            "api": ServiceHealth(HealthStatus.UNKNOWN, "API not yet started"),
            "whisper": ServiceHealth(HealthStatus.UNKNOWN, "Not yet initialized"),
            "ollama": ServiceHealth(HealthStatus.UNKNOWN, "Not yet checked"),
            "audio": ServiceHealth(HealthStatus.UNKNOWN, "Not yet initialized"),
            "tts": ServiceHealth(HealthStatus.UNKNOWN, "Not yet checked"),
        }
    
    def set_healthy(
        self,
        service: str,
        message: str = "OK",
        latency_ms: Optional[float] = None,
    ) -> None:
        """
        Mark a service as healthy.
        
        Args:
            service: Service name (e.g., "whisper", "ollama")
            message: Human-readable health message
            latency_ms: Optional latency measurement
        """
        if service not in self._services:
            logger.warning(f"Unknown service: {service}")
            return
        
        self._services[service] = ServiceHealth(
            status=HealthStatus.HEALTHY,
            message=message,
            last_check=datetime.utcnow(),
            latency_ms=latency_ms,
            error_count=self._services[service].error_count,
        )
        logger.info(f"✓ {service} healthy: {message}")
    
    def set_degraded(
        self,
        service: str,
        message: str = "Service degraded",
        latency_ms: Optional[float] = None,
    ) -> None:
        """
        Mark a service as degraded (working but with issues).
        
        WHY DEGRADED STATE EXISTS:
          Not everything is binary healthy/unhealthy. A service might be:
          - Working but slow (high latency)
          - Working but with occasional errors
          - Working but using fallback logic
          
          Users need to know: "It's working, but..."
        """
        if service not in self._services:
            logger.warning(f"Unknown service: {service}")
            return
        
        self._services[service] = ServiceHealth(
            status=HealthStatus.DEGRADED,
            message=message,
            last_check=datetime.utcnow(),
            latency_ms=latency_ms,
            error_count=self._services[service].error_count,
        )
        logger.warning(f"⚠ {service} degraded: {message}")
    
    def set_unhealthy(
        self,
        service: str,
        message: str = "Service unavailable",
        error_count_increment: int = 1,
    ) -> None:
        """
        Mark a service as unhealthy (not working).
        
        Args:
            service: Service name
            message: Error message explaining the problem
            error_count_increment: How many errors to add
        """
        if service not in self._services:
            logger.warning(f"Unknown service: {service}")
            return
        
        current = self._services[service]
        self._services[service] = ServiceHealth(
            status=HealthStatus.UNHEALTHY,
            message=message,
            last_check=datetime.utcnow(),
            error_count=current.error_count + error_count_increment,
        )
        logger.error(f"✗ {service} unhealthy: {message}")
    
    def get_service_health(self, service: str) -> ServiceHealth:
        """Get health status for a specific service."""
        return self._services.get(
            service,
            ServiceHealth(HealthStatus.UNKNOWN, f"Service '{service}' not tracked"),
        )
    
    def get_all_health(self) -> Dict[str, Dict[str, Any]]:
        """
        Get health status of all services.
        
        Returns structured data suitable for API responses.
        """
        return {service: health.to_dict() for service, health in self._services.items()}
    
    def get_overall_status(self) -> HealthStatus:
        """
        Determine overall system health from individual services.
        
        Logic:
          - If ANY service unhealthy: System unhealthy
          - If ANY service degraded: System degraded
          - Otherwise: System healthy
        
        WHY THIS MATTERS:
          Users want one answer: "Is the system working?" not 5 service states.
          But the individual states inform the overall state.
        """
        statuses = list(self._services.values())
        
        # Check for unhealthy services
        if any(s.status == HealthStatus.UNHEALTHY for s in statuses):
            return HealthStatus.UNHEALTHY
        
        # Check for degraded services
        if any(s.status == HealthStatus.DEGRADED for s in statuses):
            return HealthStatus.DEGRADED
        
        # Check if all are at least known
        if any(s.status == HealthStatus.UNKNOWN for s in statuses):
            return HealthStatus.UNKNOWN
        
        return HealthStatus.HEALTHY
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert entire health state to dictionary.
        
        Useful for API responses like GET /api/health
        """
        return {
            "status": self.get_overall_status().value,
            "timestamp": datetime.utcnow().isoformat(),
            "services": self.get_all_health(),
        }


# Singleton instance - shared across the application
_health_manager: Optional[HealthManager] = None


def get_health_manager() -> HealthManager:
    """
    Get the global health manager instance.
    
    WHY SINGLETON:
      All parts of the system need to update/read the same health state.
      Can't have multiple copies or they'll be out of sync.
    """
    global _health_manager
    if _health_manager is None:
        _health_manager = HealthManager()
    return _health_manager


def reset_health_manager() -> None:
    """Reset health manager (useful for testing)."""
    global _health_manager
    _health_manager = None
