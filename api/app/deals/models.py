from datetime import date, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Deal(Base):
    __tablename__ = "deals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_deals_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_deals_tenant_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_deals_tenant_company",
        ),
        CheckConstraint("amount_cents >= 0", name="ck_deals_amount"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_deals_currency"),
        CheckConstraint("outcome IN ('won', 'lost')", name="ck_deals_outcome"),
        Index("ix_deals_tenant_stage", "tenant_id", "stage_key"),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    contact_id: Mapped[UUID]
    company_id: Mapped[UUID | None]
    title: Mapped[str] = mapped_column(String(200))
    amount_cents: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'USD'"))
    stage_key: Mapped[str] = mapped_column(String(50))
    owner_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    expected_close: Mapped[date | None]
    custom: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[Literal["won", "lost"] | None] = mapped_column(String(4))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
