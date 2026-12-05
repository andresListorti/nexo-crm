from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.consent.models import Consent
from app.consent.schemas import ConsentCreate


class ConsentRepo:
    def __init__(self, session: Session, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id

    def append(
        self, contact_id: UUID, data: ConsentCreate, captured_by: UUID
    ) -> Consent:
        consent = Consent(
            tenant_id=self.tenant_id,
            contact_id=contact_id,
            **data.model_dump(),
            captured_at=datetime.now(UTC),
            captured_by=captured_by,
        )
        self.session.add(consent)
        self.session.flush()
        return consent

    def _query(self, contact_id: UUID):
        return (
            select(Consent)
            .where(
                Consent.tenant_id == self.tenant_id,
                Consent.contact_id == contact_id,
            )
            .order_by(
                Consent.captured_at.desc(), Consent.created_at.desc(), Consent.id.desc()
            )
        )

    def history(self, contact_id: UUID) -> list[Consent]:
        return list(self.session.scalars(self._query(contact_id)).all())

    def latest(self, contact_id: UUID, channel: str) -> Consent | None:
        return self.session.scalar(
            self._query(contact_id).where(Consent.channel == channel).limit(1)
        )
