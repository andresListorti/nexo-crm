from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from uuid import UUID

from sqlalchemy import DateTime, Engine, create_engine, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.config import get_settings


class Base(DeclarativeBase):
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


@lru_cache
def app_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def admin_engine() -> Engine:
    return create_engine(get_settings().migration_database_url, pool_pre_ping=True)


@contextmanager
def tenant_session(tenant_id: UUID) -> Iterator[Session]:
    with Session(app_engine()) as session, session.begin():
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(tenant_id)},
        )
        yield session


@contextmanager
def admin_session() -> Iterator[Session]:
    """Owner connection for operator CLI commands and tests only."""
    with Session(admin_engine()) as session, session.begin():
        yield session
