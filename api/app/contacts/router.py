from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.auth.deps import Principal, require
from app.contacts.repo import ContactRepo
from app.contacts.schemas import ContactCreate, ContactOut, ContactUpdate
from app.contacts.service import ContactService
from app.db import tenant_session
from app.http.pagination import Page, PageParams

router = APIRouter(prefix="/api/v1/contacts", tags=["contacts"])
Reader = Annotated[Principal, Depends(require("contacts:read"))]
Writer = Annotated[Principal, Depends(require("contacts:write"))]


@router.post("", response_model=ContactOut, status_code=201)
def create_contact(data: ContactCreate, principal: Writer) -> ContactOut:
    with tenant_session(principal.tenant_id) as session:
        return ContactService(ContactRepo(session, principal.tenant_id)).create(data)


@router.get("", response_model=Page[ContactOut])
def list_contacts(
    principal: Reader,
    params: Annotated[PageParams, Depends()],
    q: str | None = None,
    company_id: UUID | None = None,
) -> Page[ContactOut]:
    with tenant_session(principal.tenant_id) as session:
        return ContactService(ContactRepo(session, principal.tenant_id)).list(
            q, params, company_id
        )


@router.get("/{id}", response_model=ContactOut)
def get_contact(id: UUID, principal: Reader) -> ContactOut:
    with tenant_session(principal.tenant_id) as session:
        return ContactService(ContactRepo(session, principal.tenant_id)).get(id)


@router.patch("/{id}", response_model=ContactOut)
def update_contact(id: UUID, data: ContactUpdate, principal: Writer) -> ContactOut:
    with tenant_session(principal.tenant_id) as session:
        return ContactService(ContactRepo(session, principal.tenant_id)).update(
            id, data
        )


@router.delete("/{id}", status_code=204)
def delete_contact(id: UUID, principal: Writer) -> Response:
    with tenant_session(principal.tenant_id) as session:
        ContactService(ContactRepo(session, principal.tenant_id)).soft_delete(id)
    return Response(status_code=204)
