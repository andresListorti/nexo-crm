from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.auth.deps import Principal, require
from app.companies.repo import CompanyRepo
from app.companies.schemas import CompanyCreate, CompanyOut, CompanyUpdate
from app.companies.service import CompanyService
from app.db import tenant_session
from app.http.pagination import Page, PageParams

router = APIRouter(prefix="/api/v1/companies", tags=["companies"])
Reader = Annotated[Principal, Depends(require("companies:read"))]
Writer = Annotated[Principal, Depends(require("companies:write"))]


@router.post("", response_model=CompanyOut, status_code=201)
def create_company(data: CompanyCreate, principal: Writer) -> CompanyOut:
    with tenant_session(principal.tenant_id) as session:
        return CompanyService(CompanyRepo(session, principal.tenant_id)).create(data)


@router.get("", response_model=Page[CompanyOut])
def list_companies(
    principal: Reader,
    params: Annotated[PageParams, Depends()],
    q: str | None = None,
) -> Page[CompanyOut]:
    with tenant_session(principal.tenant_id) as session:
        return CompanyService(CompanyRepo(session, principal.tenant_id)).list(q, params)


@router.get("/{id}", response_model=CompanyOut)
def get_company(id: UUID, principal: Reader) -> CompanyOut:
    with tenant_session(principal.tenant_id) as session:
        return CompanyService(CompanyRepo(session, principal.tenant_id)).get(id)


@router.patch("/{id}", response_model=CompanyOut)
def update_company(id: UUID, data: CompanyUpdate, principal: Writer) -> CompanyOut:
    with tenant_session(principal.tenant_id) as session:
        return CompanyService(CompanyRepo(session, principal.tenant_id)).update(id, data)


@router.delete("/{id}", status_code=204)
def delete_company(id: UUID, principal: Writer) -> Response:
    with tenant_session(principal.tenant_id) as session:
        CompanyService(CompanyRepo(session, principal.tenant_id)).soft_delete(id)
    return Response(status_code=204)
