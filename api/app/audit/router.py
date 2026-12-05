from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.audit.schemas import AuditOut
from app.audit.service import list_entries
from app.auth.deps import Principal, require
from app.db import tenant_session
from app.http.pagination import Page, PageParams

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])
Reader = Annotated[Principal, Depends(require("audit:read"))]


@router.get("", response_model=Page[AuditOut])
def list_audit(
    principal: Reader,
    params: Annotated[PageParams, Depends()],
    entity: str | None = None,
    entity_id: UUID | None = None,
) -> Page[AuditOut]:
    with tenant_session(principal.tenant_id) as session:
        return list_entries(session, principal, params, entity, entity_id)
