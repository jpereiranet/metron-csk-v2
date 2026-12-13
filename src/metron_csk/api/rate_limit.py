"""In-memory deterministic sliding-window rate limiter for HTTP API (M8)."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimitExceeded(Exception):
    """Raised when a caller exceeds the configured request quota."""


class RateLimiter:
    """Sliding-window rate limiter keyed by client/user identity."""

    def __init__(
        self,
        *,
        max_requests: int = 120,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        """Record a hit for ``key`` or raise ``RateLimitExceeded`` if quota is exhausted."""
        now = self._clock()
        cutoff = now - self.window_seconds
        q = self._hits[key]
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            raise RateLimitExceeded(
                f"Rate limit exceeded for {key!r} ({self.max_requests} req/{self.window_seconds}s)"
            )
        q.append(now)
