import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client():
    settings = Settings(
        app_env="test",
        database_url="postgresql+psycopg://x",
        migration_database_url="postgresql+psycopg://x",
    )
    return TestClient(create_app(settings))


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_prod_refuses_placeholder_auth0():
    with pytest.raises(ValueError, match="AUTH0"):
        Settings(
            app_env="prod",
            database_url="postgresql+psycopg://x",
            migration_database_url="postgresql+psycopg://x",
            auth0_domain="change-me.us.auth0.com",
            auth0_audience="https://api.nexo-crm.dev",
        )


def test_prod_refuses_missing_auth0():
    with pytest.raises(ValueError, match="AUTH0"):
        Settings(
            app_env="prod",
            database_url="postgresql+psycopg://x",
            migration_database_url="postgresql+psycopg://x",
        )


def test_secret_not_in_repr():
    s = Settings(
        app_env="test",
        database_url="postgresql+psycopg://app:app-password@localhost/nexo",
        migration_database_url="postgresql+psycopg://owner:owner-password@localhost/nexo",
        anthropic_api_key="sk-ant-real-looking",
    )
    assert "sk-ant-real-looking" not in repr(s)
    assert "app-password" not in repr(s)
    assert "owner-password" not in repr(s)
