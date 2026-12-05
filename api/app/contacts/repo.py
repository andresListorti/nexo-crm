from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.contacts.models import Contact
from app.contacts.schemas import ContactCreate, ContactUpdate


class ContactRepo:
    def __init__(self, session: Session, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id

    def create(self, data: ContactCreate) -> Contact:
        contact = Contact(tenant_id=self.tenant_id, **data.model_dump(mode="json"))
        self.session.add(contact)
        self.session.flush()
        return contact

    def get(self, id: UUID) -> Contact | None:
        return self.session.scalar(
            select(Contact).where(
                Contact.id == id,
                Contact.tenant_id == self.tenant_id,
                Contact.deleted_at.is_(None),
            )
        )

    def list(
        self, q: str | None, limit: int, offset: int, company_id: UUID | None = None
    ) -> tuple[list[Contact], int]:
        filters = [Contact.tenant_id == self.tenant_id, Contact.deleted_at.is_(None)]
        if company_id is not None:
            filters.append(Contact.company_id == company_id)
        if q is not None:
            filters.append(
                or_(
                    Contact.first_name.icontains(q, autoescape=True),
                    Contact.last_name.icontains(q, autoescape=True),
                    Contact.email.icontains(q, autoescape=True),
                )
            )
        total = self.session.scalar(
            select(func.count()).select_from(Contact).where(*filters)
        )
        contacts = self.session.scalars(
            select(Contact)
            .where(*filters)
            .order_by(Contact.last_name, Contact.first_name, Contact.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(contacts), total

    def update(self, id: UUID, data: ContactUpdate) -> Contact | None:
        values = data.model_dump(mode="json", exclude_unset=True)
        if not values:
            return self.get(id)
        return self.session.scalar(
            update(Contact)
            .where(
                Contact.id == id,
                Contact.tenant_id == self.tenant_id,
                Contact.deleted_at.is_(None),
            )
            .values(**values)
            .returning(Contact)
            .execution_options(populate_existing=True)
        )

    def soft_delete(self, id: UUID) -> bool:
        deleted_id = self.session.scalar(
            update(Contact)
            .where(
                Contact.id == id,
                Contact.tenant_id == self.tenant_id,
                Contact.deleted_at.is_(None),
            )
            .values(deleted_at=datetime.now(UTC))
            .returning(Contact.id)
        )
        return deleted_id is not None
