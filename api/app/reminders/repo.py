from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.activities.models import Activity
from app.contacts.models import Contact
from app.deals.models import Deal
from app.reminders.models import Reminder
from app.tenancy.models import Tenant


def tenant_today(session: Session, tenant_id: UUID, now: datetime) -> date:
    timezone = session.scalar(select(Tenant.timezone).where(Tenant.id == tenant_id))
    return now.astimezone(ZoneInfo(timezone)).date()


class ReminderRepo:
    def __init__(self, session: Session, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id

    def _visible(self, today: date, include_snoozed: bool):
        filters = [
            Reminder.tenant_id == self.tenant_id,
            Reminder.status == "open",
            Reminder.kind != "digest",
        ]
        if not include_snoozed:
            filters.append(
                or_(Reminder.snoozed_until.is_(None), Reminder.snoozed_until <= today)
            )
        return filters

    def _details(self):
        return (
            select(Reminder, Deal, Contact, Activity)
            .outerjoin(
                Deal,
                (Deal.id == Reminder.deal_id)
                & (Deal.tenant_id == self.tenant_id)
                & Deal.deleted_at.is_(None),
            )
            .outerjoin(
                Contact,
                (Contact.id == func.coalesce(Reminder.contact_id, Deal.contact_id))
                & (Contact.tenant_id == self.tenant_id)
                & Contact.deleted_at.is_(None),
            )
            .outerjoin(
                Activity,
                (Activity.id == Reminder.activity_id)
                & (Activity.tenant_id == self.tenant_id),
            )
            .where(Reminder.tenant_id == self.tenant_id)
        )

    def list(self, today: date, include_snoozed: bool):
        return self.session.execute(
            self._details()
            .where(*self._visible(today, include_snoozed))
            .order_by(Reminder.due_on, Reminder.created_at, Reminder.id)
            .limit(500)
        ).all()

    def count(self, today: date, include_snoozed: bool) -> int:
        return self.session.scalar(
            select(func.count())
            .select_from(Reminder)
            .where(*self._visible(today, include_snoozed))
        )

    def get_for_update(self, id: UUID) -> Reminder | None:
        return self.session.scalar(
            select(Reminder)
            .where(
                Reminder.tenant_id == self.tenant_id,
                Reminder.id == id,
                Reminder.kind != "digest",
            )
            .with_for_update()
        )

    def details(self, id: UUID):
        return self.session.execute(self._details().where(Reminder.id == id)).one()

    def digest(self) -> Reminder | None:
        return self.session.scalar(
            select(Reminder)
            .where(
                Reminder.tenant_id == self.tenant_id,
                Reminder.kind == "digest",
            )
            .order_by(
                Reminder.due_on.desc(), Reminder.created_at.desc(), Reminder.id.desc()
            )
            .limit(1)
        )
