"""Small in-memory limiter: enough for one API process (this app runs a single uvicorn worker).
If the API ever runs several workers, move this to the database or Redis."""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException


class Limiter:
    def __init__(self, limit: int, window_seconds: int, message: str):
        self.limit, self.window, self.message = limit, window_seconds, message
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self.window:
            q.popleft()

    def check(self, *keys: str) -> None:
        """Raise 429 if any key is already over the limit (does not count a hit)."""
        now = time.monotonic()
        with self._lock:
            for k in keys:
                q = self._hits.get(k)
                if q is None:
                    continue
                self._trim(q, now)
                if not q:
                    del self._hits[k]
                elif len(q) >= self.limit:
                    raise HTTPException(429, self.message)

    def hit(self, *keys: str) -> None:
        now = time.monotonic()
        with self._lock:
            for k in keys:
                self._hits[k].append(now)
            if len(self._hits) > 10_000:  # sweep keys whose window has passed
                for k in [k for k, q in self._hits.items() if not q or q[-1] <= now - self.window]:
                    del self._hits[k]

    def clear(self, *keys: str) -> None:
        with self._lock:
            for k in keys:
                self._hits.pop(k, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# 5 wrong passwords for one number, or 30 from one network, in 15 minutes
login_failures = Limiter(5, 15 * 60, "Too many wrong tries. Wait 15 minutes, or ask the gym to reset your password.")
login_failures_ip = Limiter(30, 15 * 60, "Too many wrong tries from this network. Wait 15 minutes.")
# the public admission form: 10 submissions per network per 10 minutes
join_submits = Limiter(10, 10 * 60, "Too many forms sent from this network. Wait a few minutes and try again.")

# opening the form: 30 per network per minute (stops someone guessing links)
join_reads = Limiter(30, 60, "Too many tries from this network. Wait a minute and try again.")

ALL = (login_failures, login_failures_ip, join_submits, join_reads)


def client_ip(request) -> str:
    return request.client.host if request.client else "unknown"
