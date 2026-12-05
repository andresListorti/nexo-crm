from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.audit.service import record
from app.auth.deps import Principal
from app.consent.repo import ConsentRepo
from app.consent.schemas import (
    Channel,
    ConsentCreate,
    ConsentHistory,
    ConsentOut,
    CurrentStatus,
)
from app.contacts.repo import ContactRepo


def current_consent(
    session: Session, tenant_id: UUID, contact_id: UUID, channel: str
) -> CurrentStatus:
    consent = ConsentRepo(session, tenant_id).latest(contact_id, channel)
    return consent.status if consent is not None else "none"


class ConsentService:
    def __init__(self, repo: ConsentRepo):
        self.repo = repo

    def _check_contact(self, contact_id: UUID) -> None:
        if ContactRepo(self.repo.session, self.repo.tenant_id).get(contact_id) is None:
            raise HTTPException(status_code=404, detail="Contact not found")

    def append(
        self, contact_id: UUID, data: ConsentCreate, principal: Principal
    ) -> ConsentOut:
        self._check_contact(contact_id)
        consent = self.repo.append(contact_id, data, principal.user_id)
        result = ConsentOut.model_validate(consent)
        record(
            self.repo.session,
            principal,
            "consent",
            "consent",
            consent.id,
            result.model_dump(mode="json", exclude={"id"}),
        )
        return result

    def history(self, contact_id: UUID) -> ConsentHistory:
        self._check_contact(contact_id)
        history = [
            ConsentOut.model_validate(row) for row in self.repo.history(contact_id)
        ]
        current: dict[Channel, CurrentStatus] = dict.fromkeys(
            ("call", "sms", "email"), "none"
        )
        for row in history:
            if current[row.channel] == "none":
                current[row.channel] = row.status
        return ConsentHistory(current=current, history=history)
