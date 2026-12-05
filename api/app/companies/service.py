from uuid import UUID

from fastapi import HTTPException

from app.audit.service import current_principal, record
from app.companies.repo import CompanyRepo
from app.companies.schemas import CompanyCreate, CompanyOut, CompanyUpdate
from app.http.pagination import Page, PageParams
from app.packs.loader import CustomFieldError, get_pack, validate_custom
from app.tenancy.models import Tenant


class CompanyService:
    def __init__(self, repo: CompanyRepo):
        self.repo = repo

    def _validate_custom(self, custom: dict) -> dict:
        tenant = self.repo.session.get(Tenant, self.repo.tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404, detail="Tenant not found")
        try:
            return validate_custom(get_pack(tenant.pack_key), "company", custom)
        except CustomFieldError as error:
            raise HTTPException(
                status_code=422,
                detail=[{
                    "loc": ["body", "custom", error.field],
                    "msg": error.message,
                }],
            ) from error

    def create(self, data: CompanyCreate) -> CompanyOut:
        data.custom = self._validate_custom(data.custom)
        company = self.repo.create(data)
        record(
            self.repo.session,
            current_principal(),
            "create",
            "company",
            company.id,
            data.model_dump(mode="json"),
        )
        return CompanyOut.model_validate(company)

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
        before = self.get(id).model_dump(mode="json")
        if "custom" in data.model_fields_set:
            data.custom = self._validate_custom(data.custom)
        company = self.repo.update(id, data)
        if company is None:
            raise HTTPException(status_code=404, detail="Company not found")
        result = CompanyOut.model_validate(company)
        after = result.model_dump(mode="json")
        record(
            self.repo.session,
            current_principal(),
            "update",
            "company",
            id,
            {
                key: {"before": before[key], "after": after[key]}
                for key in data.model_fields_set
                if before[key] != after[key]
            },
        )
        return result

    def soft_delete(self, id: UUID) -> None:
        if not self.repo.soft_delete(id):
            raise HTTPException(status_code=404, detail="Company not found")
        record(
            self.repo.session,
            current_principal(),
            "delete",
            "company",
            id,
            {"deleted_at": {"before": None, "after": "<soft-deleted>"}},
        )
