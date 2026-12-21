"""轻量级内存滑动窗口限流（登录、AI 等敏感接口）。"""
import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import settings
from app.core.errors import AppError, ErrCode


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def enforce_rate(request: Request, scope: str, limit: int, window_seconds: int = 300) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    limiter: SlidingWindowLimiter = request.app.state.limiter
    if not limiter.allow(f"{scope}:{client_ip(request)}", limit, window_seconds):
        raise AppError(429, ErrCode.RATE_LIMITED, "操作过于频繁，请稍后再试")
