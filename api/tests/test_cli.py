import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.auth.roles import ROLE_PERMISSIONS
from app.auth.tokens import TENANT_CLAIM, verify_token
from app.db import tenant_session
from app.tenancy.models import Tenant, User


def run_cli(*args, settings, **env):
    return subprocess.run(
        [sys.executable, "-m", "app.cli", *args],
        cwd=Path(__file__).resolve().parents[1],
        env={
            **os.environ,
            "DEV_KEYS_DIR": str(settings.dev_keys_dir),
            **env,
        },
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("role", ROLE_PERMISSIONS)
@pytest.mark.parametrize("locale", [None, "es"])
def test_operator_flow(client, auth_settings, role, locale):
    locale_args = [] if locale is None else ["--locale", locale]
    tenant = run_cli(
        "create-tenant", "--name", "Demo", "--pack", "insurance_fl", *locale_args,
        settings=auth_settings,
    )
    assert tenant.returncode == 0, tenant.stderr
    tenant_id = UUID(tenant.stdout.strip())
    user = run_cli(
        "add-user", "--tenant", str(tenant_id), "--sub", "dev|operator",
        "--email", "operator@example.test", "--role", role, settings=auth_settings,
    )
    assert user.returncode == 0, user.stderr
    user_id = UUID(user.stdout.strip())
    with tenant_session(tenant_id) as session:
        stored_tenant = session.get(Tenant, tenant_id)
        assert stored_tenant.name == "Demo"
        assert stored_tenant.pack_key == "insurance_fl"
        assert stored_tenant.default_locale == (locale or "en")
        stored_user = session.get(User, user_id)
        assert stored_user.email == "operator@example.test"
        assert stored_user.role == role

    token = run_cli(
        "dev-token", "--tenant", str(tenant_id), "--sub", "dev|operator",
        "--role", role, settings=auth_settings,
    )
    assert token.returncode == 0, token.stderr
    claims = verify_token(token.stdout.strip(), auth_settings)
    assert claims[TENANT_CLAIM] == str(tenant_id)
    assert claims["sub"] == "dev|operator"
    assert set(claims["permissions"]) == ROLE_PERMISSIONS[role]
    assert claims["exp"] - claims["iat"] == 3600
    response = client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {token.stdout.strip()}"}
    )
    assert response.status_code == 200
    assert response.json()["tenant_id"] == str(tenant_id)


def test_add_user_unknown_tenant(auth_settings):
    tenant_id = uuid4()
    result = run_cli(
        "add-user", "--tenant", str(tenant_id), "--sub", "dev|unknown",
        "--email", "unknown@example.test", "--role", "admin", settings=auth_settings,
    )
    assert result.returncode != 0
    assert "Tenant not found" in result.stderr
    assert not result.stdout
    assert "Traceback" not in result.stderr
    with tenant_session(tenant_id) as session:
        assert session.scalars(select(User)).all() == []


@pytest.mark.parametrize("command", ["add-user", "dev-token"])
def test_invalid_role(auth_settings, tenant_a, command):
    args = [command, "--tenant", str(tenant_a), "--sub", "dev|bad", "--role", "root"]
    if command == "add-user":
        args += ["--email", "bad@example.test"]
    result = run_cli(*args, settings=auth_settings)
    assert result.returncode != 0
    assert "invalid choice" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("command", ["dev-keys", "dev-token"])
def test_dev_commands_refuse_prod(auth_settings, command):
    args = [command]
    if command == "dev-token":
        args += ["--tenant", str(uuid4()), "--sub", "dev|bad", "--role", "admin"]
    original = (auth_settings.dev_keys_dir / "private.pem").read_bytes()
    result = run_cli(
        *args, settings=auth_settings, APP_ENV="prod",
        AUTH0_DOMAIN="test.auth0.example", AUTH0_AUDIENCE="https://api.test.example",
    )
    assert result.returncode != 0
    assert "prod" in result.stderr
    assert not result.stdout
    assert "Traceback" not in result.stderr
    assert (auth_settings.dev_keys_dir / "private.pem").read_bytes() == original


def test_dev_keys_generation_and_overwrite(auth_settings, tmp_path):
    settings = auth_settings.model_copy(update={"dev_keys_dir": tmp_path / "keys"})
    result = run_cli("dev-keys", settings=settings)
    assert result.returncode == 0, result.stderr
    private = (settings.dev_keys_dir / "private.pem").read_bytes()
    public = (settings.dev_keys_dir / "public.pem").read_bytes()
    assert "PRIVATE KEY" not in result.stdout + result.stderr
    refused = run_cli("dev-keys", settings=settings)
    assert refused.returncode != 0
    assert "--force" in refused.stderr
    assert (settings.dev_keys_dir / "private.pem").read_bytes() == private
    assert (settings.dev_keys_dir / "public.pem").read_bytes() == public
    forced = run_cli("dev-keys", "--force", settings=settings)
    assert forced.returncode == 0, forced.stderr
    assert (settings.dev_keys_dir / "private.pem").read_bytes() != private
    token = run_cli(
        "dev-token", "--tenant", str(uuid4()), "--sub", "dev|keys", "--role", "viewer",
        "--minutes", "5", settings=settings,
    )
    assert token.returncode == 0, token.stderr
    claims = verify_token(token.stdout.strip(), settings)
    assert claims["exp"] - claims["iat"] == 300


@pytest.mark.parametrize("filename", ["private.pem", "public.pem"])
def test_dev_keys_refuses_partial_pair(auth_settings, tmp_path, filename):
    (tmp_path / filename).write_text("existing key")
    settings = auth_settings.model_copy(update={"dev_keys_dir": tmp_path})
    result = run_cli("dev-keys", settings=settings)
    assert result.returncode != 0
    assert "--force" in result.stderr
    assert (tmp_path / filename).read_text() == "existing key"
    assert len(list(tmp_path.iterdir())) == 1


def test_missing_signing_key_fails_cleanly(auth_settings, tmp_path):
    settings = auth_settings.model_copy(update={"dev_keys_dir": tmp_path})
    result = run_cli(
        "dev-token", "--tenant", str(uuid4()), "--sub", "dev|missing",
        "--role", "admin", settings=settings,
    )
    assert result.returncode != 0
    assert "key" in result.stderr.lower()
    assert "Traceback" not in result.stderr
    assert not result.stdout


def test_duplicate_user_fails_without_database_details(auth_settings, user_a):
    result = run_cli(
        "add-user", "--tenant", str(user_a.tenant_id), "--sub", user_a.auth0_sub,
        "--email", "duplicate@example.test", "--role", "admin", settings=auth_settings,
    )
    assert result.returncode != 0
    assert "database" in result.stderr.lower()
    assert "Traceback" not in result.stderr
    assert "duplicate@example.test" not in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("minutes", ["0", "-1"])
def test_nonpositive_token_lifetime(auth_settings, minutes):
    result = run_cli(
        "dev-token", "--tenant", str(uuid4()), "--sub", "dev|expiry",
        "--role", "admin", "--minutes", minutes, settings=auth_settings,
    )
    assert result.returncode != 0
    assert "minutes must be positive" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("timezone", [None, "Europe/Madrid"])
def test_create_tenant_timezone(auth_settings, timezone):
    args = [] if timezone is None else ["--timezone", timezone]
    result = run_cli("create-tenant", "--name", "Demo", "--pack", "insurance_fl",
                     *args, settings=auth_settings)
    assert result.returncode == 0, result.stderr
    with tenant_session(UUID(result.stdout.strip())) as session:
        assert session.get(Tenant, UUID(result.stdout.strip())).timezone == (
            timezone or "America/New_York"
        )


def test_create_tenant_rejects_unknown_timezone(auth_settings):
    result = run_cli("create-tenant", "--name", "Demo", "--pack", "insurance_fl",
                     "--timezone", "Mars/Base", settings=auth_settings)
    assert result.returncode != 0
    assert "Invalid IANA timezone" in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("one_tenant", [False, True])
def test_run_reminders_counts_only(monkeypatch, capsys, one_tenant):
    from app import cli
    from app.reminders import engine
    from app.reminders.engine import ScanResult

    tenant = uuid4()
    result = ScanResult(created=2, resolved=1, digest=True)
    calls = []
    monkeypatch.setattr(engine, "scan_all", lambda now, provider: (
        calls.append((now, provider)) or {tenant: result}
    ))
    monkeypatch.setattr(engine, "scan_tenant", lambda tid, now, provider: (
        calls.append((tid, now, provider)) or result
    ))
    args = ["run-reminders", "--tenant", str(tenant)] if one_tenant else ["run-reminders"]
    assert cli.main(args) == 0
    assert capsys.readouterr().out == f"{tenant}: created=2 resolved=1 digest=1\n"
    assert len(calls) == 1
    assert calls[0][-2].tzinfo is not None
    if one_tenant:
        assert calls[0][0] == tenant
