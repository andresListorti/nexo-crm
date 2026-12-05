from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.companies.schemas import CompanyCustom
from app.packs.models import Stage

Title = Annotated[str, Field(min_length=1, max_length=200)]
Amount = Annotated[int, Field(ge=0, strict=True)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}\z")]
StageKey = Annotated[str, Field(min_length=1, max_length=50)]


class DealCreate(BaseModel):
    contact_id: UUID
    company_id: UUID | None = None
    title: Title
    amount_cents: Amount
    currency: Currency = "USD"
    stage_key: StageKey
    owner_user_id: UUID | None = None
    expected_close: date | None = None
    custom: CompanyCustom = Field(default_factory=dict)


class DealUpdate(BaseModel):
    contact_id: UUID | None = None
    company_id: UUID | None = None
    title: Title | None = None
    amount_cents: Amount | None = None
    currency: Currency | None = None
    stage_key: StageKey | None = None
    owner_user_id: UUID | None = None
    expected_close: date | None = None
    custom: CompanyCustom | None = None

    @field_validator(
        "contact_id",
        "title",
        "amount_cents",
        "currency",
        "stage_key",
        "custom",
        mode="before",
    )
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class DealMove(BaseModel):
    stage_key: StageKey


class DealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contact_id: UUID
    company_id: UUID | None
    title: str
    amount_cents: int
    currency: str
    stage_key: str
    owner_user_id: UUID | None
    expected_close: date | None
    custom: dict
    closed_at: datetime | None
    outcome: Literal["won", "lost"] | None
    created_at: datetime
    updated_at: datetime


class PipelineGroup(BaseModel):
    stage: Stage
    deals: list[DealOut]
    total_cents: int
