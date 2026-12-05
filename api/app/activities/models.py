from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Activity(Base):
    __tablename__ = "activities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_activities_tenant_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "deal_id"],
            ["deals.tenant_id", "deals.id"],
            name="fk_activities_tenant_deal",
        ),
        CheckConstraint(
            "contact_id IS NOT NULL OR deal_id IS NOT NULL", name="ck_activities_target"
        ),
        CheckConstraint(
            "type IN ('note', 'call', 'email', 'task', 'stage_change')",
            name="ck_activities_type",
        ),
        CheckConstraint("char_length(body) <= 10000", name="ck_activities_body"),
        Index(
            "ix_activities_tenant_contact_created",
            "tenant_id",
            "contact_id",
            "created_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    contact_id: Mapped[UUID | None]
    deal_id: Mapped[UUID | None]
    type: Mapped[Literal["note", "call", "email", "task", "stage_change"]] = (
        mapped_column(String(20))
    )
    body: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    author_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    consent_warning: Mapped[bool] = mapped_column(server_default=text("false"))
