import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db import admin_engine, admin_session, app_engine
from app.tenancy.models import Tenant

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(os.environ.get("NEXO_ENV_FILE", REPO_ROOT / ".env"), override=True)
for variable in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
    os.environ[variable] = (
        make_url(os.environ[variable])
        .set(database="nexo_test")
        .render_as_string(hide_password=False)
    )
os.environ["APP_ENV"] = "test"


@pytest.fixture(scope="session")
def db_setup():
    get_settings.cache_clear()
    config = Config(str(REPO_ROOT / "api" / "alembic.ini"))
    command.upgrade(config, "head")
    yield
    app_engine().dispose()
    admin_engine().dispose()
    app_engine.cache_clear()
    admin_engine.cache_clear()
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def clean_db(db_setup):
    with admin_session() as session:
        session.execute(text("TRUNCATE contacts, companies, users, tenants CASCADE"))


def create_tenant(name):
    tenant_id = uuid4()
    with admin_session() as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(tenant_id)},
        )
        session.add(Tenant(id=tenant_id, name=name, pack_key="insurance_fl"))
    return tenant_id


@pytest.fixture
def tenant_a():
    return create_tenant("Tenant A")


@pytest.fixture
def tenant_b():
    return create_tenant("Tenant B")
