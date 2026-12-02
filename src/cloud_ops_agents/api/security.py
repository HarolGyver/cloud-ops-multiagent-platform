"""HTTP security controls: timing-safe API key auth, rate limiting, and hardened headers."""

from __future__ import annotations

import hmac
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Header, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

_SAFE_CORRELATION_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{8,64}$")


class SlidingWindowRateLimiter:
    """Thread-safe per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1, window_seconds)
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, client_key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._buckets[client_key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                retry_after = max(1, int(self._window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attaches strict defense-in-depth HTTP headers and safe correlation IDs."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming_cid = request.headers.get("X-Correlation-ID", "").strip()
        correlation_id = (
            incoming_cid if _SAFE_CORRELATION_ID_RE.match(incoming_cid) else uuid.uuid4().hex
        )
        request.state.correlation_id = correlation_id

        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["Cache-Control"] = "no-store"
        return response


def verify_api_key_value(provided_key: str | None, expected_key: str) -> bool:
    """Constant-time verification preventing timing side-channel attacks."""
    if not provided_key:
        return False
    return hmac.compare_digest(provided_key.encode("utf-8"), expected_key.encode("utf-8"))


def make_api_key_dependency(
    expected_key: str,
) -> Callable[..., Coroutine[Any, Any, None]]:
    """Create FastAPI dependency enforcing X-API-Key authentication.

    TODO(security): For multi-tenant production deployments, replace static API keys
    with OAuth 2.0 / OpenID Connect JWT verification (strict algorithm pinning, `exp`
    claim validation, RBAC role claims, and per-user session ownership enforcement).
    """

    async def _require_api_key(
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> None:
        if not verify_api_key_value(x_api_key, expected_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )

    return _require_api_key


def make_rate_limit_dependency(
    limiter: SlidingWindowRateLimiter,
) -> Callable[..., Coroutine[Any, Any, None]]:
    """Create FastAPI dependency enforcing per-client request rate limits."""

    async def _enforce_rate_limit(request: Request) -> None:
        client_host = request.client.host if request.client else "unknown"
        allowed, retry_after = limiter.check(client_host)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry later.",
                headers={"Retry-After": str(retry_after)},
            )

    return _enforce_rate_limit
