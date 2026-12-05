from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.companies.models import Company
from app.companies.schemas import CompanyCreate, CompanyUpdate


class CompanyRepo:
    def __init__(self, session: Session, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id

    def create(self, data: CompanyCreate) -> Company:
        company = Company(tenant_id=self.tenant_id, **data.model_dump(mode="json"))
        self.session.add(company)
        self.session.flush()
        return company

    def get(self, id: UUID) -> Company | None:
        return self.session.scalar(
            select(Company).where(
                Company.id == id,
                Company.tenant_id == self.tenant_id,
                Company.deleted_at.is_(None),
            )
        )

    def list(
        self, q: str | None, limit: int, offset: int
    ) -> tuple[list[Company], int]:
        filters = [Company.tenant_id == self.tenant_id, Company.deleted_at.is_(None)]
        if q is not None:
            filters.append(Company.name.icontains(q, autoescape=True))
        total = self.session.scalar(
            select(func.count()).select_from(Company).where(*filters)
        )
        companies = self.session.scalars(
            select(Company)
            .where(*filters)
            .order_by(Company.name, Company.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(companies), total

    def update(self, id: UUID, data: CompanyUpdate) -> Company | None:
        values = data.model_dump(mode="json", exclude_unset=True)
        if not values:
            return self.get(id)
        return self.session.scalar(
            update(Company)
            .where(
                Company.id == id,
                Company.tenant_id == self.tenant_id,
                Company.deleted_at.is_(None),
            )
            .values(**values)
            .returning(Company)
            .execution_options(populate_existing=True)
        )

    def soft_delete(self, id: UUID) -> bool:
        deleted_id = self.session.scalar(
            update(Company)
            .where(
                Company.id == id,
                Company.tenant_id == self.tenant_id,
                Company.deleted_at.is_(None),
            )
            .values(deleted_at=datetime.now(UTC))
            .returning(Company.id)
        )
        return deleted_id is not None
