"""
Application Lifecycle Manager: Coordinate startup and shutdown.

WHY THIS EXISTS:
  Startup and shutdown are not simple. Multiple services need initialization
  in the correct order, with proper error handling at each step.

PHILOSOPHY:
  Instead of scattered startup logic in main.py, routes, and various __init__ methods,
  use a dedicated lifecycle manager that coordinates the entire process.

REAL-WORLD SCENARIO:
  1. Start logging → can't proceed without it
  2. Load configuration → everything depends on this
  3. Validate paths → need config from step 2
  4. Initialize audio → might fail if no microphone
  5. Validate Whisper → might fail if binary missing
  6. Check Ollama → might fail if not running
  7. Initialize TTS → might fail if not installed
  
  If step 5 fails, should we:
    - Stop everything? (strict)
    - Continue with degraded STT? (lenient)
    - Retry? (smart)
  
  This manager makes those decisions consistent.

IMPORTANT:
  Lifecycle logic should NOT be in FastAPI lifespan event.
  FastAPI lifespan handles async startup/shutdown.
  This manager handles the orchestration.
"""

from typing import Optional, Callable, List, Tuple
from dataclasses import dataclass
import logging
import asyncio

from app.core.health_manager import get_health_manager, HealthStatus
from app.core.logger import get_logger

logger = get_logger(__name__)


@dataclass
class StartupResult:
    """Result of a startup phase."""
    success: bool
    phase: str
    message: str
    error: Optional[Exception] = None
    
    def __str__(self) -> str:
        status = "✓" if self.success else "✗"
        return f"{status} {self.phase}: {self.message}"


class ApplicationLifecycleManager:
    """
    Coordinates application startup and shutdown.
    
    RESPONSIBILITIES:
      1. Run startup phases in correct order
      2. Handle failures gracefully (fail-fast vs continue)
      3. Track startup results for health checks
      4. Coordinate service initialization
      5. Manage shutdown cleanup
    
    WHY NOT IN MAIN.PY:
      - Startup logic becomes unreadable (100+ lines)
      - Hard to test individual startup phases
      - Difficult to add new services
      - Mixing FastAPI async with sync code
    
    WHY NOT IN SERVICE __init__:
      - Each service initializing itself is unpredictable
      - Can't control order
      - Can't retry intelligently
      - Can't track overall progress
    """
    
    def __init__(self):
        """Initialize lifecycle manager."""
        self._startup_phases: List[Tuple[str, Callable]] = []
        self._shutdown_handlers: List[Callable] = []
        self._startup_results: List[StartupResult] = []
        self.health = get_health_manager()
    
    def register_startup_phase(
        self,
        name: str,
        handler: Callable,
    ) -> None:
        """
        Register a startup phase.
        
        Phases run in registration order. If a phase fails, later phases
        may or may not run depending on failure severity.
        
        Args:
            name: Phase name (e.g., "Validate Whisper")
            handler: Callable that performs the phase
                    Should return (success: bool, message: str)
        """
        self._startup_phases.append((name, handler))
    
    def register_shutdown_handler(self, handler: Callable) -> None:
        """
        Register a shutdown handler.
        
        Handlers run in REVERSE registration order (LIFO).
        This ensures dependencies are cleaned up in reverse order.
        
        WHY LIFO (Last In, First Out):
          If we initialized: A → B → C
          We should shutdown: C → B → A
          
          Why? If C depends on B, we must shut down C before B.
        """
        self._shutdown_handlers.append(handler)
    
    async def run_startup(self) -> bool:
        """
        Run all startup phases.
        
        Returns:
            True if all phases succeeded, False otherwise
        """
        logger.info("=" * 60)
        logger.info("APPLICATION STARTUP SEQUENCE STARTING")
        logger.info("=" * 60)
        
        all_success = True
        
        for phase_name, handler in self._startup_phases:
            try:
                logger.info(f"\n[{phase_name}] Starting...")
                
                # Handler can be sync or async
                if asyncio.iscoroutinefunction(handler):
                    result = await handler()
                else:
                    result = handler()
                
                # Result can be bool or (bool, str) tuple
                if isinstance(result, tuple):
                    success, message = result
                else:
                    success = result
                    message = "OK" if success else "FAILED"
                
                startup_result = StartupResult(
                    success=success,
                    phase=phase_name,
                    message=message,
                )
                self._startup_results.append(startup_result)
                
                if success:
                    logger.info(f"✓ [{phase_name}] {message}")
                else:
                    logger.error(f"✗ [{phase_name}] {message}")
                    all_success = False
                    
            except Exception as e:
                logger.exception(f"✗ [{phase_name}] Caught exception: {str(e)}")
                startup_result = StartupResult(
                    success=False,
                    phase=phase_name,
                    message=f"Exception: {str(e)}",
                    error=e,
                )
                self._startup_results.append(startup_result)
                all_success = False
        
        logger.info("\n" + "=" * 60)
        if all_success:
            logger.info("✓ APPLICATION STARTUP SUCCESSFUL")
        else:
            logger.warning("⚠ APPLICATION STARTUP COMPLETED WITH ERRORS")
        logger.info("=" * 60)
        
        return all_success
    
    async def run_shutdown(self) -> None:
        """
        Run all shutdown handlers in reverse order.
        
        Shutdown handlers should NOT fail the application. Even if one
        handler has an error, others should still run.
        """
        logger.info("=" * 60)
        logger.info("APPLICATION SHUTDOWN SEQUENCE STARTING")
        logger.info("=" * 60)
        
        # Run in reverse order (LIFO)
        for handler in reversed(self._shutdown_handlers):
            try:
                logger.info(f"Shutting down {handler.__name__}...")
                
                if asyncio.iscoroutinefunction(handler):
                    await handler()
                else:
                    handler()
                    
                logger.info(f"✓ {handler.__name__} shut down cleanly")
                
            except Exception as e:
                logger.error(f"✗ Shutdown error in {handler.__name__}: {str(e)}")
                # Continue with next handler even if this one fails
        
        logger.info("=" * 60)
        logger.info("✓ APPLICATION SHUTDOWN COMPLETE")
        logger.info("=" * 60)
    
    def get_startup_results(self) -> List[StartupResult]:
        """Get results of all startup phases."""
        return self._startup_results
    
    def startup_successful(self) -> bool:
        """Check if all startup phases succeeded."""
        return all(r.success for r in self._startup_results)
    
    def get_startup_summary(self) -> str:
        """
        Get human-readable summary of startup.
        
        Useful for logging or displaying to users.
        """
        lines = ["STARTUP SUMMARY:"]
        for result in self._startup_results:
            lines.append(f"  {result}")
        
        success_count = sum(1 for r in self._startup_results if r.success)
        total_count = len(self._startup_results)
        lines.append(f"\nResult: {success_count}/{total_count} phases successful")
        
        return "\n".join(lines)


# Global instance - used by main.py
_lifecycle_manager: Optional[ApplicationLifecycleManager] = None


def get_lifecycle_manager() -> ApplicationLifecycleManager:
    """Get global lifecycle manager instance."""
    global _lifecycle_manager
    if _lifecycle_manager is None:
        _lifecycle_manager = ApplicationLifecycleManager()
    return _lifecycle_manager


def reset_lifecycle_manager() -> None:
    """Reset lifecycle manager (useful for testing)."""
    global _lifecycle_manager
    _lifecycle_manager = None
