from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ai.models import AISuggestion


class SuggestionRepo:
    def __init__(self, session: Session, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id

    def count_since(self, since: datetime) -> int:
        # Serialize generation per tenant so concurrent calls cannot bypass the cap.
        self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:tenant))"),
            {"tenant": str(self.tenant_id)},
        )
        return self.session.scalar(
            select(func.count())
            .select_from(AISuggestion)
            .where(
                AISuggestion.tenant_id == self.tenant_id,
                AISuggestion.created_at >= since,
            )
        )

    def create(self, values: dict) -> AISuggestion:
        row = AISuggestion(tenant_id=self.tenant_id, **values)
        self.session.add(row)
        self.session.flush()
        return row

    def get(self, id: UUID) -> AISuggestion | None:
        return self.session.scalar(
            select(AISuggestion)
            .where(
                AISuggestion.tenant_id == self.tenant_id,
                AISuggestion.id == id,
            )
            .with_for_update()
        )

    def list(self, contact_id: UUID, status: str | None):
        query = select(AISuggestion).where(
            AISuggestion.tenant_id == self.tenant_id,
            AISuggestion.contact_id == contact_id,
        )
        if status is not None:
            query = query.where(AISuggestion.status == status)
        return self.session.scalars(
            query.order_by(
                AISuggestion.created_at.desc(),
                AISuggestion.id.desc(),
            )
        ).all()
