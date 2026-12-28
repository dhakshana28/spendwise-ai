"""Simple in-memory sliding-window rate limiter middleware."""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client IP sliding-window rate limiter."""

    def __init__(self, app, requests_per_minute: int = 120) -> None:
        super().__init__(app)
        self.limit = requests_per_minute
        self.window = 60.0
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    async def dispatch(self, request: Request, call_next):
        if os.environ.get("APP_ENV") == "test" or request.url.path in {"/health", "/api/v1/health", "/docs", "/openapi.json"}:
            return await call_next(request)
        client_host = request.client.host if request.client else "unknown"
        now = time.monotonic()
        cutoff = now - self.window
        with self._lock:
            bucket = self._hits[client_host]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": {
                            "code": "rate_limit_exceeded",
                            "message": "Too many requests. Please slow down and retry shortly.",
                        }
                    },
                )
            bucket.append(now)
        return await call_next(request)
