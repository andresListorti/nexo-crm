from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.auth.tokens import TENANT_CLAIM, AuthError, verify_token
from app.db import tenant_session
from app.tenancy.models import User

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    sub: str
    user_id: UUID
    tenant_id: UUID
    role: str
    permissions: frozenset[str]


def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    try:
        if credentials is None:
            raise AuthError
        claims = verify_token(credentials.credentials, request.app.state.settings)
    except AuthError:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    tenant_id = UUID(claims[TENANT_CLAIM])
    with tenant_session(tenant_id) as session:
        user = session.scalar(
            select(User).where(
                User.tenant_id == tenant_id,
                User.auth0_sub == claims["sub"],
            )
        )
        if user is None:
            raise HTTPException(status_code=403, detail="Forbidden")
        principal = Principal(
            sub=claims["sub"],
            user_id=user.id,
            tenant_id=tenant_id,
            role=user.role,
            permissions=frozenset(claims.get("permissions", [])),
        )
    request.state.principal_sub = principal.sub
    return principal


def require(permission: str) -> Callable[..., Principal]:
    def dependency(
        principal: Annotated[Principal, Depends(get_principal)],
    ) -> Principal:
        if permission not in principal.permissions:
            raise HTTPException(status_code=403, detail="Forbidden")
        return principal

    return dependency
