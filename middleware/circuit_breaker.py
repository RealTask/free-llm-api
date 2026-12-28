"""
Circuit Breaker

Protects the API from repeatedly calling failing providers and avoids
wasting quota on non-retryable errors.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    """State of a provider circuit breaker."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breakers."""

    failure_threshold: int = 3
    recovery_timeout: float = 30.0
    half_open_max_calls: int = 1
    success_threshold: int = 2


def is_retryable_error(error: Any) -> bool:
    """Return True when an error is likely transient and worth retrying."""
    if isinstance(error, asyncio.TimeoutError):
        return True

    message = str(error).lower()
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)

    if isinstance(status, int):
        if status in (401, 403, 404, 400, 422):
            return False
        if status == 429 or status >= 500:
            return True

    non_retryable = (
        "invalid api key",
        "unauthorized",
        "forbidden",
        "authentication",
        "permission denied",
        "bad request",
        "not found",
        "invalid model",
    )
    if any(token in message for token in non_retryable):
        return False

    retryable = (
        "timeout",
        "timed out",
        "rate limit",
        "too many requests",
        "429",
        "500",
        "502",
        "503",
        "504",
        "overloaded",
        "connection",
        "temporarily unavailable",
        "service unavailable",
    )
    return any(token in message for token in retryable)


class CircuitBreaker:
    """Per-provider circuit breaker (closed -> open -> half-open -> closed)."""

    def __init__(self, name: str, config: Optional[CircuitBreakerConfig] = None):
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self.state = CircuitState.CLOSED
        self.failures = 0
        self.consecutive_successes = 0
        self._opened_at: Optional[float] = None
        self._half_open_calls = 0
        self._last_error: Optional[str] = None

    def can_execute(self) -> bool:
        """Check whether a request is allowed, transitioning state as needed."""
        now = time.monotonic()
        if self.state == CircuitState.CLOSED:
            return True

        if self.state == CircuitState.OPEN:
            elapsed = now - (self._opened_at or 0.0)
            if elapsed >= self.config.recovery_timeout:
                self.state = CircuitState.HALF_OPEN
                self._half_open_calls = 0
                self.consecutive_successes = 0
                logger.info("Circuit half-open for %s", self.name)
            else:
                return False

        # Half-open: allow a limited number of probe requests
        if self._half_open_calls < self.config.half_open_max_calls:
            self._half_open_calls += 1
            return True
        return False

    def record_success(self):
        """Record a successful request."""
        self._last_error = None
        if self.state == CircuitState.HALF_OPEN:
            self.consecutive_successes += 1
            if self.consecutive_successes >= self.config.success_threshold:
                self.state = CircuitState.CLOSED
                self.failures = 0
                self._opened_at = None
                self._half_open_calls = 0
                logger.info("Circuit closed for %s", self.name)
        else:
            self.failures = 0

    def record_failure(self, error: Any = None, *, retryable: Optional[bool] = None):
        """Record a failed request; non-retryable errors do not open the circuit."""
        if error is not None:
            self._last_error = str(error)[:300]
        if retryable is False or (retryable is None and error is not None and not is_retryable_error(error)):
            # Auth/config errors are the caller's fault, not a provider health signal.
            return

        self.failures += 1
        if self.state == CircuitState.HALF_OPEN:
            self._open()
            return
        if self.failures >= self.config.failure_threshold:
            self._open()

    def _open(self):
        self.state = CircuitState.OPEN
        self._opened_at = time.monotonic()
        self._half_open_calls = 0
        logger.warning("Circuit opened for %s after %d failures", self.name, self.failures)

    def reset(self):
        """Reset the breaker to a clean closed state."""
        self.state = CircuitState.CLOSED
        self.failures = 0
        self.consecutive_successes = 0
        self._opened_at = None
        self._half_open_calls = 0
        self._last_error = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "state": self.state.value,
            "failures": self.failures,
            "consecutive_successes": self.consecutive_successes,
            "last_error": self._last_error,
        }


class CircuitBreakerRegistry:
    """Manages circuit breakers for all providers."""

    def __init__(self, config: Optional[CircuitBreakerConfig] = None):
        self.config = config or CircuitBreakerConfig()
        self._breakers: Dict[str, CircuitBreaker] = {}

    def get(self, name: str) -> CircuitBreaker:
        name = name.lower()
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(name, self.config)
        return self._breakers[name]

    def record_success(self, name: str):
        self.get(name).record_success()

    def record_failure(self, name: str, error: Any = None, *, retryable: Optional[bool] = None):
        self.get(name).record_failure(error, retryable=retryable)

    def is_available(self, name: str) -> bool:
        return self.get(name).can_execute()

    def reset(self, name: Optional[str] = None):
        if name:
            self.get(name).reset()
        else:
            for breaker in self._breakers.values():
                breaker.reset()

    def to_dict(self) -> Dict[str, Dict[str, Any]]:
        return {name: breaker.to_dict() for name, breaker in self._breakers.items()}
