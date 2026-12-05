from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Tenant(Base):
    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(200))
    pack_key: Mapped[str] = mapped_column(String(100))
    default_locale: Mapped[str] = mapped_column(String(2), server_default=text("'en'"))

    timezone: Mapped[str] = mapped_column(
        String(64), server_default=text("'America/New_York'")
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "auth0_sub", name="uq_users_tenant_sub"),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    auth0_sub: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(32))
