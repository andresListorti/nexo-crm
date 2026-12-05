from collections import OrderedDict, deque
from collections.abc import Callable
from math import ceil
from threading import Lock
from time import monotonic

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int = 1_048_576) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    length = int(value)
                    if length < 0:
                        raise ValueError
                except ValueError:
                    await JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)(
                        scope, receive, send
                    )
                    return
                if length > self.max_bytes:
                    await self.reject(scope, receive, send)
                    return

        # Buffer at most max_bytes before dispatch, including for routes that never
        # read their body. No downstream side effects occur on oversized input.
        messages: deque[Message] = deque()
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > self.max_bytes:
                await self.reject(scope, receive, send)
                return
            messages.append(message)
            if not message.get("more_body", False):
                break

        async def replay() -> Message:
            if messages:
                return messages.popleft()
            return await receive()

        await self.app(scope, replay, send)

    async def reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        await JSONResponse({"detail": "Request body too large"}, status_code=413)(
            scope, receive, send
        )


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                if scope["path"].startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RateLimitMiddleware:
    """In-memory sliding window, per process; Redis-backed limiting is for M2.

    Authentication must populate state.principal_sub before this middleware runs
    to use a subject budget. Otherwise use the connection IP, never forwarded
    headers supplied by the client. No JWT decoding or database access here.
    """

    def __init__(
        self,
        app: ASGIApp,
        rate_limit_per_minute: int = 100,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if rate_limit_per_minute < 1:
            raise ValueError("rate_limit_per_minute must be positive")
        self.app = app
        self.limit = rate_limit_per_minute
        self.clock = clock
        self.windows: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self.lock = Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        subject = getattr(request.state, "principal_sub", None)
        key = (
            ("sub", subject)
            if subject
            else ("ip", request.client.host if request.client else "unknown")
        )
        retry_after = self.check_limit(key)
        if retry_after:
            await JSONResponse(
                {"detail": "Too many requests"},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def check_limit(self, key: tuple[str, str]) -> int:
        with self.lock:
            now = self.clock()
            cutoff = now - 60
            # Keys are ordered by most recent accepted request. Remove inactive
            # keys as well as expired timestamps to avoid retaining every IP.
            while self.windows:
                oldest = next(iter(self.windows))
                if self.windows[oldest][-1] > cutoff:
                    break
                self.windows.popitem(last=False)
            window = self.windows.setdefault(key, deque())
            while window and window[0] <= cutoff:
                window.popleft()
            if len(window) >= self.limit:
                return max(1, ceil(window[0] + 60 - now))
            window.append(now)
            self.windows.move_to_end(key)
            return 0
