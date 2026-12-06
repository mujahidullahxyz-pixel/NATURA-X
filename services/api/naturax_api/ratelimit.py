"""In-process sliding-window rate limiting for authentication.

A single API process has one limiter; when several API replicas run, point
``NATURAX_REDIS_URL``-style shared storage at a real limiter (documented in
docs/security/nx-001-security-remediation.md). This module implements the
smallest correct thing for the alpha: bounded memory, thread-safe counters and
an explicit ``Retry-After``.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from .config import (
    LOGIN_MAX_FAILURES,
    LOGIN_WINDOW_SECONDS,
    RATE_LIMIT_ENABLED,
    REGISTER_MAX_ATTEMPTS,
    REGISTER_WINDOW_SECONDS,
)


class SlidingWindowLimiter:
    def __init__(self, max_events: int, window_seconds: float, max_keys: int = 50_000):
        self.max_events = max(1, max_events)
        self.window_seconds = max(1.0, float(window_seconds))
        self.max_keys = max_keys
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = 0.0

    def _prune(self, events: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while events and events[0] <= cutoff:
            events.popleft()

    def _sweep(self, now: float) -> None:
        if len(self._events) <= self.max_keys:
            return
        for key in [k for k, v in self._events.items() if not v or v[-1] <= now - self.window_seconds]:
            self._events.pop(key, None)

    def retry_after(self, key: str) -> int:
        """Seconds until another attempt is allowed; 0 when allowed now."""
        if not RATE_LIMIT_ENABLED:
            return 0
        now = time.monotonic()
        with self._lock:
            events = self._events.get(key)
            if not events:
                return 0
            self._prune(events, now)
            if len(events) < self.max_events:
                return 0
            return max(1, int(round(self.window_seconds - (now - events[0]))))

    def record(self, key: str) -> None:
        if not RATE_LIMIT_ENABLED:
            return
        now = time.monotonic()
        with self._lock:
            if now - self._last_sweep > self.window_seconds:
                self._last_sweep = now
                self._sweep(now)
            events = self._events.setdefault(key, deque())
            self._prune(events, now)
            events.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


login_limiter = SlidingWindowLimiter(LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS)
register_limiter = SlidingWindowLimiter(REGISTER_MAX_ATTEMPTS, REGISTER_WINDOW_SECONDS)


def client_key(request, suffix: str = "") -> str:
    """Rate-limit key for a request. Proxies are trusted only when configured."""
    from .config import TRUST_PROXY_HEADERS

    host = None
    if TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            host = forwarded.split(",")[0].strip()
    if not host and request.client:
        host = request.client.host
    return f"{host or 'unknown'}:{suffix}"
