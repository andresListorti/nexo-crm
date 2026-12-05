from alembic import context
from sqlalchemy import create_engine, pool

from app.companies.models import Company  # noqa: F401
from app.config import get_settings
from app.contacts.models import Contact  # noqa: F401
from app.db import Base
from app.tenancy.models import Tenant, User  # noqa: F401

target_metadata = Base.metadata


def run_migrations_offline():
    context.configure(
        url=get_settings().migration_database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    engine = create_engine(
        get_settings().migration_database_url, poolclass=pool.NullPool
    )
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
