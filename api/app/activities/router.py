from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime

from app.activities.repo import ActivityRepo
from app.activities.schemas import ActivityCreate, ActivityOut, ActivityUpdate
from app.activities.service import ActivityService
from app.auth.deps import Principal, require
from app.db import tenant_session
from app.http.pagination import Page, PageParams

router = APIRouter(prefix="/api/v1", tags=["activities"])
Reader = Annotated[Principal, Depends(require("contacts:read"))]
Writer = Annotated[Principal, Depends(require("contacts:write"))]


@router.post("/activities", response_model=ActivityOut, status_code=201)
def create_activity(data: ActivityCreate, principal: Writer) -> ActivityOut:
    with tenant_session(principal.tenant_id) as session:
        return ActivityService(
            ActivityRepo(session, principal.tenant_id), principal
        ).create(data)


@router.patch("/activities/{id}", response_model=ActivityOut)
def update_activity(id: UUID, data: ActivityUpdate, principal: Writer) -> ActivityOut:
    with tenant_session(principal.tenant_id) as session:
        return ActivityService(
            ActivityRepo(session, principal.tenant_id), principal
        ).update(id, data)


@router.get("/contacts/{id}/timeline", response_model=Page[ActivityOut])
def contact_timeline(
    id: UUID,
    principal: Reader,
    params: Annotated[PageParams, Depends()],
) -> Page[ActivityOut]:
    with tenant_session(principal.tenant_id) as session:
        return ActivityService(
            ActivityRepo(session, principal.tenant_id), principal
        ).timeline(id, params)


@router.get("/tasks", response_model=list[ActivityOut])
def list_tasks(
    principal: Reader,
    due_before: AwareDatetime | None = None,
    done: bool = False,
) -> list[ActivityOut]:
    with tenant_session(principal.tenant_id) as session:
        return ActivityService(
            ActivityRepo(session, principal.tenant_id), principal
        ).tasks(due_before, done)
