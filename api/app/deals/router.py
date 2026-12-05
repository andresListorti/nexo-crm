from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.auth.deps import Principal, require
from app.db import tenant_session
from app.deals.repo import DealRepo
from app.deals.schemas import DealCreate, DealMove, DealOut, DealUpdate, PipelineGroup
from app.deals.service import DealService
from app.http.pagination import Page, PageParams

router = APIRouter(prefix="/api/v1", tags=["deals"])
Reader = Annotated[Principal, Depends(require("deals:read"))]
Writer = Annotated[Principal, Depends(require("deals:write"))]


@router.post("/deals", response_model=DealOut, status_code=201)
def create_deal(data: DealCreate, principal: Writer) -> DealOut:
    with tenant_session(principal.tenant_id) as session:
        return DealService(DealRepo(session, principal.tenant_id), principal).create(
            data
        )


@router.get("/deals", response_model=Page[DealOut])
def list_deals(
    principal: Reader,
    params: Annotated[PageParams, Depends()],
    q: str | None = None,
    stage_key: str | None = None,
    contact_id: UUID | None = None,
) -> Page[DealOut]:
    with tenant_session(principal.tenant_id) as session:
        return DealService(DealRepo(session, principal.tenant_id), principal).list(
            q, params, stage_key, contact_id
        )


@router.get("/deals/{id}", response_model=DealOut)
def get_deal(id: UUID, principal: Reader) -> DealOut:
    with tenant_session(principal.tenant_id) as session:
        return DealService(DealRepo(session, principal.tenant_id), principal).get(id)


@router.patch("/deals/{id}", response_model=DealOut)
def update_deal(id: UUID, data: DealUpdate, principal: Writer) -> DealOut:
    with tenant_session(principal.tenant_id) as session:
        return DealService(DealRepo(session, principal.tenant_id), principal).update(
            id, data
        )


@router.delete("/deals/{id}", status_code=204)
def delete_deal(id: UUID, principal: Writer) -> Response:
    with tenant_session(principal.tenant_id) as session:
        DealService(DealRepo(session, principal.tenant_id), principal).soft_delete(id)
    return Response(status_code=204)


@router.post("/deals/{id}/move", response_model=DealOut)
def move_deal(id: UUID, data: DealMove, principal: Writer) -> DealOut:
    with tenant_session(principal.tenant_id) as session:
        return DealService(DealRepo(session, principal.tenant_id), principal).update(
            id, DealUpdate(stage_key=data.stage_key), move=True
        )


@router.get("/pipeline", response_model=list[PipelineGroup])
def get_pipeline(principal: Reader) -> list[PipelineGroup]:
    with tenant_session(principal.tenant_id) as session:
        return DealService(DealRepo(session, principal.tenant_id), principal).pipeline()
