from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.activities.models import Activity
from app.contacts.models import Contact
from app.deals.models import Deal


class ActivityRepo:
    def __init__(self, session: Session, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id

    def _filters(self):
        contacts = select(Contact.id).where(
            Contact.tenant_id == self.tenant_id, Contact.deleted_at.is_(None)
        )
        deals = select(Deal.id).where(
            Deal.tenant_id == self.tenant_id,
            Deal.deleted_at.is_(None),
            Deal.contact_id.in_(contacts),
        )
        return [
            Activity.tenant_id == self.tenant_id,
            or_(Activity.contact_id.is_(None), Activity.contact_id.in_(contacts)),
            or_(Activity.deal_id.is_(None), Activity.deal_id.in_(deals)),
        ]

    def create(self, values: dict) -> Activity:
        activity = Activity(tenant_id=self.tenant_id, **values)
        self.session.add(activity)
        self.session.flush()
        return activity

    def get(self, id: UUID) -> Activity | None:
        return self.session.scalar(
            select(Activity)
            .where(Activity.id == id, *self._filters())
            .with_for_update()
        )

    def update(self, activity: Activity, values: dict) -> None:
        for key, value in values.items():
            setattr(activity, key, value)
        self.session.flush()

    def timeline(self, contact_id: UUID, limit: int, offset: int):
        deals = select(Deal.id).where(
            Deal.tenant_id == self.tenant_id,
            Deal.contact_id == contact_id,
            Deal.deleted_at.is_(None),
        )
        filters = [
            *self._filters(),
            or_(Activity.contact_id == contact_id, Activity.deal_id.in_(deals)),
        ]
        total = self.session.scalar(
            select(func.count()).select_from(Activity).where(*filters)
        )
        rows = self.session.scalars(
            select(Activity)
            .where(*filters)
            .order_by(Activity.created_at.desc(), Activity.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return rows, total

    def tasks(self, due_before: datetime | None, done: bool):
        filters = [*self._filters(), Activity.type == "task"]
        filters.append(
            Activity.done_at.is_not(None) if done else Activity.done_at.is_(None)
        )
        if due_before is not None:
            filters.append(Activity.due_at <= due_before)
        return self.session.scalars(
            select(Activity)
            .where(*filters)
            .order_by(
                Activity.due_at.asc().nulls_last(), Activity.created_at, Activity.id
            )
        ).all()
