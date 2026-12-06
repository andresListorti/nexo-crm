from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.auth.deps import Principal, require
from app.db import tenant_session
from app.reminders.repo import ReminderRepo
from app.reminders.schemas import (
    DigestOut,
    ReminderCount,
    ReminderList,
    ReminderOut,
    SnoozeIn,
)
from app.reminders.service import ReminderService

router = APIRouter(prefix="/api/v1/reminders", tags=["reminders"])
Reader = Annotated[Principal, Depends(require("reminders:read"))]
Writer = Annotated[Principal, Depends(require("reminders:write"))]


@router.get("", response_model=ReminderList)
def list_reminders(principal: Reader, include_snoozed: bool = False) -> ReminderList:
    with tenant_session(principal.tenant_id) as session:
        return ReminderService(
            ReminderRepo(session, principal.tenant_id), principal
        ).list(include_snoozed)


@router.get("/count", response_model=ReminderCount)
def count_reminders(principal: Reader, include_snoozed: bool = False) -> ReminderCount:
    with tenant_session(principal.tenant_id) as session:
        return ReminderService(
            ReminderRepo(session, principal.tenant_id), principal
        ).count(include_snoozed)


@router.get("/digest", response_model=DigestOut | None)
def latest_digest(principal: Reader) -> DigestOut | None:
    with tenant_session(principal.tenant_id) as session:
        return ReminderService(
            ReminderRepo(session, principal.tenant_id), principal
        ).digest()


@router.post("/{id}/done", response_model=ReminderOut)
def done_reminder(id: UUID, principal: Writer) -> ReminderOut:
    with tenant_session(principal.tenant_id) as session:
        return ReminderService(
            ReminderRepo(session, principal.tenant_id), principal
        ).done(id)


@router.post("/{id}/snooze", response_model=ReminderOut)
def snooze_reminder(id: UUID, data: SnoozeIn, principal: Writer) -> ReminderOut:
    with tenant_session(principal.tenant_id) as session:
        return ReminderService(
            ReminderRepo(session, principal.tenant_id), principal
        ).snooze(id, data.days)
