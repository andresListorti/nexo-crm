from collections.abc import Callable
from time import monotonic

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.http.middleware import (
    BodySizeLimitMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)


def create_app(
    settings: Settings | None = None,
    *,
    rate_limit_clock: Callable[[], float] = monotonic,
) -> FastAPI:
    app = FastAPI()
    app.state.settings = settings if settings is not None else get_settings()
    settings = app.state.settings

    # Last added runs first: headers and CORS also cover 413/429 responses.
    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(
        RateLimitMiddleware,
        rate_limit_per_minute=settings.rate_limit_per_minute,
        clock=rate_limit_clock,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
