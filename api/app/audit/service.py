import json
import re
from collections.abc import AsyncIterator
from contextvars import ContextVar
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.schemas import AuditOut
from app.auth.deps import Principal, get_principal
from app.http.pagination import Page, PageParams

Action = Literal[
    "create", "update", "delete", "stage_change", "consent", "ai_accept", "ai_reject",
    "resolve", "done", "snooze"
]
_principal: ContextVar[Principal | None] = ContextVar("audit_principal", default=None)
_secret_keys = {
    "password",
    "passwd",
    "secret",
    "clientsecret",
    "apikey",
    "token",
    "accesstoken",
    "refreshtoken",
    "idtoken",
    "authorization",
    "cookie",
    "setcookie",
    "privatekey",
    "credentials",
    "credential",
    "databaseurl",
    "migrationdatabaseurl",
}


async def audit_principal(
    principal: Annotated[Principal, Depends(get_principal)],
) -> AsyncIterator[None]:
    """Bind the verified actor across the request's synchronous worker thread."""
    token = _principal.set(principal)
    try:
        yield
    finally:
        _principal.reset(token)


def current_principal() -> Principal:
    principal = _principal.get()
    if principal is None:
        raise RuntimeError("Audit principal is not bound to this request")
    return principal


def sanitize(value):
    """Copy JSON data, redacting credentials and bounding stored field values."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", key.lower())
            if normalized in _secret_keys or normalized.endswith(
                ("password", "secret", "apikey", "token")
            ):
                result[key] = "<redacted>"
            elif (
                key == "custom"
                and len(json.dumps(item, ensure_ascii=False).encode("utf-8")) > 16_384
            ):
                result[key] = "<truncated>"
            else:
                result[key] = sanitize(item)
        return result
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str) and len(value) > 2000:
        return "<truncated>"
    return value


def record(
    session: Session,
    principal: Principal,
    action: Action,
    entity: str,
    entity_id: UUID | None,
    diff: dict,
) -> None:
    # Task 1 owns the model; lazy import also permits table-free unit tests.
    from app.audit.models import AuditEntry

    session.add(
        AuditEntry(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            diff=sanitize(diff),
        )
    )
    session.flush()


def list_entries(
    session: Session,
    principal: Principal,
    params: PageParams,
    entity: str | None = None,
    entity_id: UUID | None = None,
) -> Page[AuditOut]:
    from app.audit.models import AuditEntry

    filters = [AuditEntry.tenant_id == principal.tenant_id]
    if entity is not None:
        filters.append(AuditEntry.entity == entity)
    if entity_id is not None:
        filters.append(AuditEntry.entity_id == entity_id)
    total = session.scalar(select(func.count()).select_from(AuditEntry).where(*filters))
    entries = session.scalars(
        select(AuditEntry)
        .where(*filters)
        .order_by(AuditEntry.at.desc(), AuditEntry.id.desc())
        .limit(params.limit)
        .offset(params.offset)
    ).all()
    return Page[AuditOut](
        items=[AuditOut.model_validate(entry) for entry in entries],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


def record_system(
    session: Session,
    tenant_id: UUID,
    action: Action,
    entity: str,
    entity_id: UUID | None,
    diff: dict,
) -> None:
    """Record a background write in the caller's transaction without a user actor."""
    from app.audit.models import AuditEntry

    session.add(AuditEntry(
        tenant_id=tenant_id, actor_user_id=None, action=action,
        entity=entity, entity_id=entity_id, diff=sanitize(diff),
    ))
    session.flush()
