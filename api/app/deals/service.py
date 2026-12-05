from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.activities.models import Activity
from app.audit.service import record
from app.auth.deps import Principal
from app.companies.repo import CompanyRepo
from app.contacts.repo import ContactRepo
from app.deals.models import Deal
from app.deals.repo import DealRepo
from app.deals.schemas import DealCreate, DealOut, DealUpdate, PipelineGroup
from app.http.pagination import Page, PageParams
from app.packs.loader import CustomFieldError, get_pack, validate_custom
from app.packs.models import Stage
from app.tenancy.models import Tenant, User


class DealService:
    def __init__(self, repo: DealRepo, principal: Principal):
        self.repo = repo
        self.principal = principal

    def _pack(self):
        tenant = self.repo.session.get(Tenant, self.repo.tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404, detail="Tenant not found")
        return get_pack(tenant.pack_key)

    def _stage(self, key: str) -> Stage:
        stages = self._pack().pipeline
        for stage in stages:
            if stage.key == key:
                return stage
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["body", "stage_key"],
                    "msg": f"Invalid stage. Valid keys: {', '.join(stage.key for stage in stages)}",
                }
            ],
        )

    def _validate(self, values: dict) -> dict:
        session, tenant = self.repo.session, self.repo.tenant_id
        for field, repo, label in [
            ("contact_id", ContactRepo(session, tenant), "Contact"),
            ("company_id", CompanyRepo(session, tenant), "Company"),
        ]:
            if values.get(field) is not None and repo.get(values[field]) is None:
                raise HTTPException(status_code=404, detail=f"{label} not found")
        if values.get("owner_user_id") is not None:
            owner = session.scalar(
                select(User).where(
                    User.tenant_id == tenant, User.id == values["owner_user_id"]
                )
            )
            if owner is None:
                raise HTTPException(status_code=404, detail="Owner not found")
        if "custom" in values:
            try:
                values["custom"] = validate_custom(
                    self._pack(), "deal", values["custom"]
                )
            except CustomFieldError as error:
                raise HTTPException(
                    status_code=422,
                    detail=[
                        {
                            "loc": ["body", "custom", error.field],
                            "msg": error.message,
                        }
                    ],
                ) from None
        return values

    @staticmethod
    def _closing(stage: Stage) -> dict:
        outcome = "won" if stage.is_won else "lost" if stage.is_lost else None
        return {"outcome": outcome, "closed_at": datetime.now(UTC) if outcome else None}

    def _get(self, id: UUID, *, lock: bool = False) -> Deal:
        deal = self.repo.get(id, lock=lock)
        if deal is None:
            raise HTTPException(status_code=404, detail="Deal not found")
        return deal

    def create(self, data: DealCreate) -> DealOut:
        stage = self._stage(data.stage_key)
        values = self._validate(data.model_dump())
        deal = self.repo.create({**values, **self._closing(stage)})
        result = DealOut.model_validate(deal)
        record(
            self.repo.session,
            self.principal,
            "create",
            "deal",
            deal.id,
            result.model_dump(mode="json"),
        )
        return result

    def get(self, id: UUID) -> DealOut:
        return DealOut.model_validate(self._get(id))

    def list(
        self,
        q: str | None,
        params: PageParams,
        stage_key: str | None,
        contact_id: UUID | None,
    ) -> Page[DealOut]:
        deals, total = self.repo.list(
            q, params.limit, params.offset, stage_key, contact_id
        )
        return Page[DealOut](
            items=[DealOut.model_validate(d) for d in deals],
            total=total,
            limit=params.limit,
            offset=params.offset,
        )

    def update(self, id: UUID, data: DealUpdate, *, move: bool = False) -> DealOut:
        deal = self._get(id, lock=True)
        before = DealOut.model_validate(deal).model_dump(mode="json")
        values = self._validate(data.model_dump(exclude_unset=True))
        changed_stage = "stage_key" in values and values["stage_key"] != deal.stage_key
        if "stage_key" in values:
            stage = self._stage(values["stage_key"])
            if changed_stage:
                values.update(self._closing(stage))
        self.repo.update(deal, values)
        result = DealOut.model_validate(deal)
        after = result.model_dump(mode="json")
        diff = {
            key: {"before": before[key], "after": after[key]}
            for key in values
            if before[key] != after[key]
        }
        if changed_stage or move:
            self.repo.session.add(
                Activity(
                    tenant_id=self.repo.tenant_id,
                    contact_id=deal.contact_id,
                    deal_id=deal.id,
                    type="stage_change",
                    body=f"{before['stage_key']} → {deal.stage_key}",
                    author_user_id=self.principal.user_id,
                )
            )
            record(
                self.repo.session,
                self.principal,
                "stage_change",
                "deal",
                id,
                {
                    key: value
                    for key, value in diff.items()
                    if key in ("stage_key", "closed_at", "outcome")
                },
            )
        if not move:
            record(self.repo.session, self.principal, "update", "deal", id, diff)
        return result

    def soft_delete(self, id: UUID) -> None:
        deal = self._get(id, lock=True)
        self.repo.soft_delete(deal)
        record(
            self.repo.session,
            self.principal,
            "delete",
            "deal",
            id,
            {"deleted_at": {"before": None, "after": deal.deleted_at.isoformat()}},
        )

    def pipeline(self) -> list[PipelineGroup]:
        deals, _ = self.repo.list(None, None)
        groups = []
        for stage in sorted(self._pack().pipeline, key=lambda stage: stage.order):
            items = [
                DealOut.model_validate(deal)
                for deal in deals
                if deal.stage_key == stage.key
            ]
            groups.append(
                PipelineGroup(
                    stage=stage,
                    deals=items,
                    total_cents=sum(deal.amount_cents for deal in items),
                )
            )
        return groups
