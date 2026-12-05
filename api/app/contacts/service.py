from uuid import UUID

from fastapi import HTTPException

from app.companies.repo import CompanyRepo
from app.contacts.repo import ContactRepo
from app.contacts.schemas import ContactCreate, ContactOut, ContactUpdate
from app.http.pagination import Page, PageParams


class ContactService:
    def __init__(self, repo: ContactRepo):
        self.repo = repo
        self.companies = CompanyRepo(repo.session, repo.tenant_id)

    def _check_company(self, company_id: UUID | None) -> None:
        if company_id is not None and self.companies.get(company_id) is None:
            raise HTTPException(status_code=404, detail="Company not found")

    def create(self, data: ContactCreate) -> ContactOut:
        self._check_company(data.company_id)
        return ContactOut.model_validate(self.repo.create(data))

    def get(self, id: UUID) -> ContactOut:
        contact = self.repo.get(id)
        if contact is None:
            raise HTTPException(status_code=404, detail="Contact not found")
        return ContactOut.model_validate(contact)

    def list(
        self, q: str | None, params: PageParams, company_id: UUID | None = None
    ) -> Page[ContactOut]:
        contacts, total = self.repo.list(q, params.limit, params.offset, company_id)
        return Page[ContactOut](
            items=[ContactOut.model_validate(contact) for contact in contacts],
            total=total,
            limit=params.limit,
            offset=params.offset,
        )

    def update(self, id: UUID, data: ContactUpdate) -> ContactOut:
        self.get(id)
        if "company_id" in data.model_fields_set:
            self._check_company(data.company_id)
        contact = self.repo.update(id, data)
        if contact is None:
            raise HTTPException(status_code=404, detail="Contact not found")
        return ContactOut.model_validate(contact)

    def soft_delete(self, id: UUID) -> None:
        if not self.repo.soft_delete(id):
            raise HTTPException(status_code=404, detail="Contact not found")
