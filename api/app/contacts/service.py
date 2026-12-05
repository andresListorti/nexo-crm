from uuid import UUID

from fastapi import HTTPException

from app.audit.service import current_principal, record
from app.companies.repo import CompanyRepo
from app.contacts.repo import ContactRepo
from app.contacts.schemas import ContactCreate, ContactOut, ContactUpdate
from app.http.pagination import Page, PageParams
from app.packs.loader import CustomFieldError, get_pack, validate_custom
from app.tenancy.models import Tenant


class ContactService:
    def __init__(self, repo: ContactRepo):
        self.repo = repo
        self.companies = CompanyRepo(repo.session, repo.tenant_id)

    def _check_company(self, company_id: UUID | None) -> None:
        if company_id is not None and self.companies.get(company_id) is None:
            raise HTTPException(status_code=404, detail="Company not found")

    def _validate_custom(self, custom: dict) -> dict:
        tenant = self.repo.session.get(Tenant, self.repo.tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404, detail="Tenant not found")
        try:
            return validate_custom(get_pack(tenant.pack_key), "contact", custom)
        except CustomFieldError as error:
            raise HTTPException(
                status_code=422,
                detail=[{
                    "loc": ["body", "custom", error.field],
                    "msg": error.message,
                }],
            ) from error

    def create(self, data: ContactCreate) -> ContactOut:
        data.custom = self._validate_custom(data.custom)
        self._check_company(data.company_id)
        contact = self.repo.create(data)
        record(
            self.repo.session,
            current_principal(),
            "create",
            "contact",
            contact.id,
            data.model_dump(mode="json"),
        )
        return ContactOut.model_validate(contact)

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
        before = self.get(id).model_dump(mode="json")
        if "custom" in data.model_fields_set:
            data.custom = self._validate_custom(data.custom)
        if "company_id" in data.model_fields_set:
            self._check_company(data.company_id)
        contact = self.repo.update(id, data)
        if contact is None:
            raise HTTPException(status_code=404, detail="Contact not found")
        result = ContactOut.model_validate(contact)
        after = result.model_dump(mode="json")
        record(
            self.repo.session,
            current_principal(),
            "update",
            "contact",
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
            raise HTTPException(status_code=404, detail="Contact not found")
        record(
            self.repo.session,
            current_principal(),
            "delete",
            "contact",
            id,
            {"deleted_at": {"before": None, "after": "<soft-deleted>"}},
        )
