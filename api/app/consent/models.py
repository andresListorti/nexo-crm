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
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Consent(Base):
    __tablename__ = "consents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            name="fk_consents_tenant_contact",
        ),
        CheckConstraint(
            "channel IN ('call', 'sms', 'email')", name="ck_consents_channel"
        ),
        CheckConstraint("status IN ('granted', 'revoked')", name="ck_consents_status"),
        Index(
            "ix_consents_tenant_contact_channel_captured",
            "tenant_id",
            "contact_id",
            "channel",
            "captured_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    contact_id: Mapped[UUID]
    channel: Mapped[Literal["call", "sms", "email"]] = mapped_column(String(5))
    status: Mapped[Literal["granted", "revoked"]] = mapped_column(String(7))
    source: Mapped[str] = mapped_column(String(100))
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    captured_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
