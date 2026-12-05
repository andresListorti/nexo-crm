from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deals.models import Deal


class DealRepo:
    def __init__(self, session: Session, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id

    def _filters(self):
        return [Deal.tenant_id == self.tenant_id, Deal.deleted_at.is_(None)]

    def create(self, values: dict) -> Deal:
        deal = Deal(tenant_id=self.tenant_id, **values)
        self.session.add(deal)
        self.session.flush()
        return deal

    def get(self, id: UUID, *, lock: bool = False) -> Deal | None:
        query = select(Deal).where(Deal.id == id, *self._filters())
        if lock:
            query = query.with_for_update()
        return self.session.scalar(query)

    def list(
        self,
        q: str | None,
        limit: int | None,
        offset: int = 0,
        stage_key: str | None = None,
        contact_id: UUID | None = None,
    ) -> tuple[list[Deal], int]:
        filters = self._filters()
        if q is not None:
            filters.append(Deal.title.icontains(q, autoescape=True))
        if stage_key is not None:
            filters.append(Deal.stage_key == stage_key)
        if contact_id is not None:
            filters.append(Deal.contact_id == contact_id)
        total = self.session.scalar(
            select(func.count()).select_from(Deal).where(*filters)
        )
        query = select(Deal).where(*filters).order_by(Deal.created_at, Deal.id)
        deals = self.session.scalars(query.limit(limit).offset(offset)).all()
        return list(deals), total

    def update(self, deal: Deal, values: dict) -> Deal:
        for key, value in values.items():
            setattr(deal, key, value)
        self.session.flush()
        return deal

    def soft_delete(self, deal: Deal) -> None:
        self.update(deal, {"deleted_at": datetime.now(UTC)})
