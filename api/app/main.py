from collections.abc import Callable
from time import monotonic
from typing import Annotated

from fastapi import Depends, FastAPI
from starlette.middleware.cors import CORSMiddleware

from app.audit.router import router as audit_router
from app.audit.service import audit_principal
from app.auth.deps import Principal, get_principal
from app.companies.router import router as companies_router
from app.config import Settings, get_settings
from app.contacts.router import router as contacts_router
from app.http.middleware import (
    BodySizeLimitMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)
from app.packs.router import router as packs_router


def create_app(
    settings: Settings | None = None,
    *,
    rate_limit_clock: Callable[[], float] = monotonic,
) -> FastAPI:
    app = FastAPI(
        title="Nexo CRM API",
        version="1.0.0",
        description="Bilingual (EN/ES) multi-tenant CRM. Demo data only.",
    )
    app.state.settings = settings if settings is not None else get_settings()
    settings = app.state.settings
    app.include_router(companies_router, dependencies=[Depends(audit_principal)])
    app.include_router(contacts_router, dependencies=[Depends(audit_principal)])
    app.include_router(audit_router)
    app.include_router(packs_router)

    from app.deals.router import router as deals_router; app.include_router(deals_router)  # noqa: I001

    from app.consent.router import router as consent_router; app.include_router(consent_router)  # noqa: I001

    from app.activities.router import router as activities_router; app.include_router(activities_router)  # noqa: I001

    from app.ai.router import router as ai_router; app.include_router(ai_router)  # noqa: I001
    from app.reminders.router import router as reminders_router; app.include_router(reminders_router)  # noqa: I001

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

    @app.get("/api/v1/me")
    def me(principal: Annotated[Principal, Depends(get_principal)]) -> dict:
        return {
            "sub": principal.sub,
            "user_id": str(principal.user_id),
            "tenant_id": str(principal.tenant_id),
            "role": principal.role,
            "permissions": sorted(principal.permissions),
        }

    return app
