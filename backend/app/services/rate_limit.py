"""In-memory sliding-window login brute-force rate limiter."""

from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
import time


class LoginRateLimiter:
    """Tracks failed login attempts per (client_ip, username) and total login requests per IP."""

    def __init__(
        self,
        max_failures: int = 5,
        window_seconds: int = 60,
        max_ip_requests: int = 30,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.max_ip_requests = max_ip_requests
        self._lock = Lock()
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._ip_requests: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check_allowed(self, client_ip: str, username: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for the login attempt."""
        now = time.monotonic()
        user_key = f"{client_ip}:{username.strip().lower()}"
        with self._lock:
            ip_bucket = self._ip_requests[client_ip]
            self._prune(ip_bucket, now)
            if len(ip_bucket) >= self.max_ip_requests:
                retry = max(1, int(self.window_seconds - (now - ip_bucket[0])) + 1)
                return False, retry

            fail_bucket = self._failures[user_key]
            self._prune(fail_bucket, now)
            if len(fail_bucket) >= self.max_failures:
                retry = max(1, int(self.window_seconds - (now - fail_bucket[0])) + 1)
                return False, retry

            ip_bucket.append(now)
            return True, 0

    def record_failure(self, client_ip: str, username: str) -> None:
        now = time.monotonic()
        user_key = f"{client_ip}:{username.strip().lower()}"
        with self._lock:
            fail_bucket = self._failures[user_key]
            self._prune(fail_bucket, now)
            fail_bucket.append(now)

    def record_success(self, client_ip: str, username: str) -> None:
        user_key = f"{client_ip}:{username.strip().lower()}"
        with self._lock:
            self._failures.pop(user_key, None)
