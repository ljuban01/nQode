"""Thread-safe sliding-window limiter for requests per minute."""

import threading
import time
from collections import deque


class RateLimiter:
    """Allow at most `limit` calls in any `window` seconds.

    A sliding window lets the first `limit` calls start at once, which is faster
    than evenly spaced calls, and never exceeds the limit.
    """

    def __init__(self, limit, window=60.0, clock=time.monotonic, sleep=time.sleep):
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self._limit = limit
        self._window = window
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._calls = deque()
        self._paused_until = 0.0

    def acquire(self):
        while True:
            with self._lock:
                now = self._clock()
                while self._calls and now - self._calls[0] >= self._window:
                    self._calls.popleft()
                wait = self._paused_until - now
                if len(self._calls) >= self._limit:
                    wait = max(wait, self._calls[0] + self._window - now)
                if wait <= 0:
                    self._calls.append(now)
                    return
            self._sleep(wait)

    def pause(self, seconds):
        """Hold back all threads, used when the server returns HTTP 429."""
        with self._lock:
            self._paused_until = max(self._paused_until, self._clock() + seconds)
