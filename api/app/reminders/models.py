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
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.activities.models import Activity  # noqa: F401
from app.db import Base
from app.deals.models import Deal  # noqa: F401


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "dedupe_key", name="uq_reminders_tenant_dedupe"),
        ForeignKeyConstraint(["tenant_id", "deal_id"], ["deals.tenant_id", "deals.id"],
                             name="fk_reminders_tenant_deal"),
        ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"],
                             name="fk_reminders_tenant_contact"),
        ForeignKeyConstraint(["tenant_id", "activity_id"], ["activities.tenant_id", "activities.id"],
                             name="fk_reminders_tenant_activity"),
        CheckConstraint("kind IN ('task_due', 'rule', 'digest')", name="ck_reminders_kind"),
        CheckConstraint("status IN ('open', 'done', 'resolved')", name="ck_reminders_status"),
        CheckConstraint("char_length(body) <= 4000", name="ck_reminders_body_length"),
        CheckConstraint("body IS NULL OR kind = 'digest'", name="ck_reminders_digest_body"),
        Index("ix_reminders_tenant_status_due", "tenant_id", "status", "due_on"),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    kind: Mapped[Literal["task_due", "rule", "digest"]] = mapped_column(String(10))
    rule_key: Mapped[str | None] = mapped_column(String(50))
    deal_id: Mapped[UUID | None]
    contact_id: Mapped[UUID | None]
    activity_id: Mapped[UUID | None]
    due_on: Mapped[date]
    status: Mapped[Literal["open", "done", "resolved"]] = mapped_column(
        String(10), server_default=text("'open'")
    )
    snoozed_until: Mapped[date | None]
    body: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(100))
    dedupe_key: Mapped[str] = mapped_column(String(200))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
