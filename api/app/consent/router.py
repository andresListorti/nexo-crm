from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.deps import Principal, require
from app.consent.repo import ConsentRepo
from app.consent.schemas import ConsentCreate, ConsentHistory, ConsentOut
from app.consent.service import ConsentService
from app.db import tenant_session

router = APIRouter(prefix="/api/v1/contacts/{id}/consents", tags=["consents"])
Reader = Annotated[Principal, Depends(require("contacts:read"))]
Writer = Annotated[Principal, Depends(require("contacts:write"))]


@router.post("", response_model=ConsentOut, status_code=201)
def append_consent(id: UUID, data: ConsentCreate, principal: Writer) -> ConsentOut:
    with tenant_session(principal.tenant_id) as session:
        return ConsentService(ConsentRepo(session, principal.tenant_id)).append(
            id, data, principal
        )


@router.get("", response_model=ConsentHistory)
def get_consents(id: UUID, principal: Reader) -> ConsentHistory:
    with tenant_session(principal.tenant_id) as session:
        return ConsentService(ConsentRepo(session, principal.tenant_id)).history(id)
