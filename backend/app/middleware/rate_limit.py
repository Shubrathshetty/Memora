import hashlib
import json
import time
from collections import defaultdict, deque

from starlette.types import ASGIApp, Receive, Scope, Send


class RateLimitMiddleware:
    """In-memory sliding-window rate limiter per API key / client IP and endpoint class."""

    def __init__(
        self,
        app: ASGIApp,
        general_per_minute: int = 120,
        embedding_per_minute: int = 30,
        compaction_per_minute: int = 5,
        window_seconds: int = 60,
    ) -> None:
        self.app = app
        self.limits = {
            "general": general_per_minute,
            "embedding": embedding_per_minute,
            "compaction": compaction_per_minute,
        }
        self.window_seconds = window_seconds
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def _classify_request(self, method: str, path: str) -> str | None:
        if path == "/health" or method == "OPTIONS":
            return None
        if path.startswith("/v1/compaction"):
            return "compaction"
        if path == "/v1/memories/search" or (
            path.startswith("/v1/memories") and method in {"POST", "PATCH"}
        ):
            return "embedding"
        if path.startswith("/v1/"):
            return "general"
        return None

    def _extract_client_id(self, scope: Scope) -> str:
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth_header = headers.get(b"authorization", b"").decode("latin1")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
            return f"key:{digest}"

        cookie_header = headers.get(b"cookie", b"").decode("latin1")
        if "memora_session=" in cookie_header:
            digest = hashlib.sha256(cookie_header.encode("utf-8")).hexdigest()[:16]
            return f"sess:{digest}"

        client = scope.get("client")
        host = client[0] if client else "unknown"
        return f"ip:{host}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        path = scope.get("path", "")
        bucket_class = self._classify_request(method, path)
        if bucket_class is None:
            await self.app(scope, receive, send)
            return

        limit = self.limits[bucket_class]
        client_id = self._extract_client_id(scope)
        key = (bucket_class, client_id)

        now = time.monotonic()
        cutoff = now - self.window_seconds
        timestamps = self._hits[key]
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

        if len(timestamps) >= limit:
            retry_after = max(1, int(self.window_seconds - (now - timestamps[0])) + 1)
            await self._send_429(send, retry_after)
            return

        timestamps.append(now)
        await self.app(scope, receive, send)

    @staticmethod
    async def _send_429(send: Send, retry_after: int) -> None:
        payload = json.dumps(
            {
                "error": {
                    "code": "rate_limit_exceeded",
                    "message": "Rate limit exceeded",
                }
            }
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"retry-after", str(retry_after).encode("ascii")),
                    (b"content-length", str(len(payload)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload})
