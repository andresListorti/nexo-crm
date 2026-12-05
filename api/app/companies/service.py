from uuid import UUID

from fastapi import HTTPException

from app.companies.repo import CompanyRepo
from app.companies.schemas import CompanyCreate, CompanyOut, CompanyUpdate
from app.http.pagination import Page, PageParams


class CompanyService:
    def __init__(self, repo: CompanyRepo):
        self.repo = repo

    def create(self, data: CompanyCreate) -> CompanyOut:
        return CompanyOut.model_validate(self.repo.create(data))

    def get(self, id: UUID) -> CompanyOut:
        company = self.repo.get(id)
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")
        return CompanyOut.model_validate(company)

    def list(self, q: str | None, params: PageParams) -> Page[CompanyOut]:
        companies, total = self.repo.list(q, params.limit, params.offset)
        return Page[CompanyOut](
            items=[CompanyOut.model_validate(company) for company in companies],
            total=total,
            limit=params.limit,
            offset=params.offset,
        )

    def update(self, id: UUID, data: CompanyUpdate) -> CompanyOut:
        company = self.repo.update(id, data)
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")
        return CompanyOut.model_validate(company)

    def soft_delete(self, id: UUID) -> None:
        if not self.repo.soft_delete(id):
            raise HTTPException(status_code=404, detail="Company not found")
