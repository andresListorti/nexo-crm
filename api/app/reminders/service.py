from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException

from app.audit.service import record
from app.auth.deps import Principal
from app.packs.loader import get_pack
from app.reminders.repo import ReminderRepo, tenant_today
from app.reminders.schemas import (
    ContactRef,
    DealRef,
    DigestOut,
    ReminderCount,
    ReminderList,
    ReminderOut,
)
from app.tenancy.models import Tenant


def utc_now() -> datetime:
    return datetime.now(UTC)


class ReminderService:
    def __init__(self, repo: ReminderRepo, principal: Principal):
        self.repo = repo
        self.principal = principal
        self.now = utc_now()
        self.today = tenant_today(repo.session, repo.tenant_id, self.now)
        tenant = repo.session.get(Tenant, repo.tenant_id)
        self.labels = {
            rule.key: rule.label for rule in get_pack(tenant.pack_key).reminders
        }

    def _out(self, row) -> ReminderOut:
        reminder, deal, contact, activity = row
        return ReminderOut(
            id=reminder.id,
            kind=reminder.kind,
            rule_key=reminder.rule_key,
            label=self.labels.get(reminder.rule_key)
            if reminder.kind == "rule"
            else None,
            due_on=reminder.due_on,
            status=reminder.status,
            snoozed_until=reminder.snoozed_until,
            deal=DealRef(id=deal.id, title=deal.title) if deal else None,
            contact=ContactRef(
                id=contact.id, name=f"{contact.first_name} {contact.last_name}"
            )
            if contact
            else None,
            task_body=activity.body[:200]
            if activity and reminder.kind == "task_due"
            else None,
        )

    def list(self, include_snoozed: bool) -> ReminderList:
        return ReminderList(
            today=self.today,
            items=[
                self._out(row) for row in self.repo.list(self.today, include_snoozed)
            ],
        )

    def count(self, include_snoozed: bool) -> ReminderCount:
        return ReminderCount(open=self.repo.count(self.today, include_snoozed))

    def digest(self) -> DigestOut | None:
        row = self.repo.digest()
        return (
            DigestOut(
                date=row.due_on, body=row.body, provider=row.provider, model=row.model
            )
            if row
            else None
        )

    def _open(self, id: UUID):
        row = self.repo.get_for_update(id)
        if row is None:
            raise HTTPException(status_code=404, detail="Reminder not found")
        if row.status != "open":
            raise HTTPException(status_code=409, detail="Reminder is not open")
        return row

    def done(self, id: UUID) -> ReminderOut:
        row = self._open(id)
        row.status = "done"
        row.done_at = self.now
        row.done_by_user_id = self.principal.user_id
        record(
            self.repo.session,
            self.principal,
            "done",
            "reminder",
            id,
            {"status": "done"},
        )
        return self._out(self.repo.details(id))

    def snooze(self, id: UUID, days: int) -> ReminderOut:
        row = self._open(id)
        row.snoozed_until = self.today + timedelta(days=days)
        record(
            self.repo.session,
            self.principal,
            "snooze",
            "reminder",
            id,
            {"snoozed_until": row.snoozed_until.isoformat()},
        )
        return self._out(self.repo.details(id))
