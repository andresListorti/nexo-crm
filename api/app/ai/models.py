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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AISuggestion(Base):
    __tablename__ = "ai_suggestions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_ai_suggestions_tenant_contact",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["users.tenant_id", "users.id"],
            name="fk_ai_suggestions_tenant_created_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decided_by"],
            ["users.tenant_id", "users.id"],
            name="fk_ai_suggestions_tenant_decided_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "activity_id"],
            ["activities.tenant_id", "activities.id"],
            name="fk_ai_suggestions_tenant_activity",
        ),
        CheckConstraint(
            "kind IN ('summary', 'followup', 'score')", name="ck_ai_suggestions_kind"
        ),
        CheckConstraint(
            "channel IN ('email', 'sms', 'call')", name="ck_ai_suggestions_channel"
        ),
        CheckConstraint("language IN ('en', 'es')", name="ck_ai_suggestions_language"),
        CheckConstraint(
            "status IN ('proposed', 'accepted', 'rejected')",
            name="ck_ai_suggestions_status",
        ),
        Index("ix_ai_suggestions_tenant_created", "tenant_id", "created_at"),
        Index(
            "ix_ai_suggestions_tenant_contact_created",
            "tenant_id",
            "contact_id",
            "created_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    contact_id: Mapped[UUID]
    kind: Mapped[Literal["summary", "followup", "score"]] = mapped_column(Text)
    channel: Mapped[Literal["email", "sms", "call"] | None] = mapped_column(Text)
    language: Mapped[Literal["en", "es"] | None] = mapped_column(Text)
    input_hash: Mapped[str] = mapped_column(String(64))
    output: Mapped[dict] = mapped_column(JSONB)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    status: Mapped[Literal["proposed", "accepted", "rejected"]] = mapped_column(
        Text, server_default=text("'proposed'")
    )
    created_by: Mapped[UUID]
    decided_by: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activity_id: Mapped[UUID | None]
