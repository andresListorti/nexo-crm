import os
from hashlib import sha1
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db import admin_engine, admin_session, app_engine, tenant_session
from app.main import create_app
from app.tenancy.models import Tenant, User

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_DATABASE = f"nexo_test_{sha1(str(REPO_ROOT).encode()).hexdigest()[:8]}"
load_dotenv(os.environ.get("NEXO_ENV_FILE", REPO_ROOT / ".env"), override=True)
for variable in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
    os.environ[variable] = (
        make_url(os.environ[variable])
        .set(database=TEST_DATABASE)
        .render_as_string(hide_password=False)
    )
os.environ["APP_ENV"] = "test"


@pytest.fixture(scope="session")
def db_setup():
    # Serialize suites in the same worktree, including database creation/migrations.
    # Different worktrees use different databases and advisory locks.
    bootstrap_engine = create_engine(
        make_url(os.environ["MIGRATION_DATABASE_URL"]).set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    with bootstrap_engine.connect() as connection:
        connection.execute(
            text("SELECT pg_advisory_lock(hashtext(:database))"),
            {"database": TEST_DATABASE},
        )
        try:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :database"),
                {"database": TEST_DATABASE},
            ).scalar()
            if not exists:
                # The identifier contains only a fixed prefix and hexadecimal digits.
                connection.exec_driver_sql(f'CREATE DATABASE "{TEST_DATABASE}"')
            yield from _run_database_tests()
        finally:
            connection.execute(
                text("SELECT pg_advisory_unlock(hashtext(:database))"),
                {"database": TEST_DATABASE},
            )
    bootstrap_engine.dispose()


def _run_database_tests():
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
        session.execute(
            text(
                "TRUNCATE ai_suggestions, activities, contacts, companies, users, tenants CASCADE"
            )
        )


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


@pytest.fixture(scope="session")
def dev_keys_dir(tmp_path_factory):
    directory = tmp_path_factory.mktemp("dev-keys")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (directory / "private.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (directory / "public.pem").write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return directory


@pytest.fixture
def auth_settings(db_setup, dev_keys_dir, monkeypatch):
    from app.auth.tokens import _jwks_client

    settings = get_settings()
    monkeypatch.setattr(settings, "dev_keys_dir", dev_keys_dir)
    _jwks_client.cache_clear()
    yield settings
    _jwks_client.cache_clear()


@pytest.fixture
def client(auth_settings):
    with TestClient(create_app(auth_settings)) as test_client:
        yield test_client


@pytest.fixture
def prod_client(auth_settings):
    settings = auth_settings.model_copy(
        update={
            "app_env": "prod",
            "auth0_domain": "test.auth0.example",
            "auth0_audience": "https://api.test.example",
        }
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def create_user(tenant_id, sub, role):
    with tenant_session(tenant_id) as session:
        user = User(
            tenant_id=tenant_id,
            auth0_sub=sub,
            role=role,
            email=f"{role}@example.test",
        )
        session.add(user)
        session.flush()
        session.refresh(user)
        session.expunge(user)
    return user


@pytest.fixture
def user_a(tenant_a):
    return create_user(tenant_a, "auth0|user-a", "admin")


@pytest.fixture
def user_b(tenant_b):
    return create_user(tenant_b, "auth0|user-b", "agent")


@pytest.fixture
def viewer_a(tenant_a):
    return create_user(tenant_a, "auth0|viewer-a", "viewer")


@pytest.fixture
def auth(auth_settings):
    from app.auth.roles import ROLE_PERMISSIONS
    from tests.factories import make_token

    def headers(user, **overrides):
        permissions = overrides.pop("permissions", sorted(ROLE_PERMISSIONS[user.role]))
        token = make_token(user.auth0_sub, user.tenant_id, permissions, **overrides)
        return {"Authorization": f"Bearer {token}"}

    return headers
