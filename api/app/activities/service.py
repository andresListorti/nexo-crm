from datetime import datetime
from uuid import UUID

from fastapi import HTTPException

from app.activities.repo import ActivityRepo
from app.activities.schemas import ActivityCreate, ActivityOut, ActivityUpdate
from app.audit.service import record
from app.auth.deps import Principal
from app.consent.service import current_consent
from app.contacts.repo import ContactRepo
from app.deals.repo import DealRepo
from app.http.pagination import Page, PageParams


class ActivityService:
    def __init__(self, repo: ActivityRepo, principal: Principal):
        self.repo = repo
        self.principal = principal

    def _check_contact(self, contact_id: UUID) -> None:
        if ContactRepo(self.repo.session, self.repo.tenant_id).get(contact_id) is None:
            raise HTTPException(status_code=404, detail="Contact not found")

    def create(self, data: ActivityCreate) -> ActivityOut:
        contact_id = data.contact_id
        if contact_id is not None:
            self._check_contact(contact_id)
        if data.deal_id is not None:
            deal = DealRepo(self.repo.session, self.repo.tenant_id).get(data.deal_id)
            if deal is None:
                raise HTTPException(status_code=404, detail="Deal not found")
            self._check_contact(deal.contact_id)
            if contact_id is not None and contact_id != deal.contact_id:
                raise HTTPException(
                    status_code=422, detail="Deal does not belong to the contact"
                )
            contact_id = deal.contact_id
        warning = False
        if data.type in ("call", "email"):
            warning = (
                current_consent(
                    self.repo.session, self.repo.tenant_id, contact_id, data.type
                )
                != "granted"
            )
        activity = self.repo.create(
            {
                **data.model_dump(),
                "author_user_id": self.principal.user_id,
                "consent_warning": warning,
            }
        )
        result = ActivityOut.model_validate(activity)
        record(
            self.repo.session,
            self.principal,
            "create",
            "activity",
            activity.id,
            result.model_dump(mode="json"),
        )
        return result

    def update(self, id: UUID, data: ActivityUpdate) -> ActivityOut:
        activity = self.repo.get(id)
        if activity is None:
            raise HTTPException(status_code=404, detail="Activity not found")
        if activity.type == "stage_change":
            raise HTTPException(status_code=409, detail="Stage changes are immutable")
        before = ActivityOut.model_validate(activity).model_dump(mode="json")
        values = data.model_dump(exclude_unset=True)
        self.repo.update(activity, values)
        result = ActivityOut.model_validate(activity)
        after = result.model_dump(mode="json")
        record(
            self.repo.session,
            self.principal,
            "update",
            "activity",
            id,
            {
                key: {"before": before[key], "after": after[key]}
                for key in values
                if before[key] != after[key]
            },
        )
        return result

    def timeline(self, contact_id: UUID, params: PageParams) -> Page[ActivityOut]:
        self._check_contact(contact_id)
        rows, total = self.repo.timeline(contact_id, params.limit, params.offset)
        return Page[ActivityOut](
            items=[ActivityOut.model_validate(row) for row in rows],
            total=total,
            limit=params.limit,
            offset=params.offset,
        )

    def tasks(self, due_before: datetime | None, done: bool) -> list[ActivityOut]:
        return [
            ActivityOut.model_validate(row) for row in self.repo.tasks(due_before, done)
        ]
