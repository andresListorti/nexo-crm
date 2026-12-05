"""Isolated local job-search instance: init | up | token (no secret output)."""

import argparse
import os
import secrets
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Stable private-instance identity; no personal data is encoded here.
TENANT_ID = "b16a9a35-881f-5c3b-bdc7-279d682a619a"
TOKEN_PROGRAM = f'''
import argparse
from uuid import UUID
from sqlalchemy import select, text
from app.cli import execute
from app.config import get_settings
from app.db import admin_session
from app.tenancy.models import Tenant, User

settings = get_settings()
if settings.app_env != "dev":
    raise RuntimeError("Private instance requires dev mode")
private = settings.dev_keys_dir / "private.pem"
public = settings.dev_keys_dir / "public.pem"
if not private.exists() and not public.exists():
    execute(argparse.Namespace(command="dev-keys", force=False))
tenant_id = UUID("{TENANT_ID}")
# Validate signing keys before provisioning anything.
token = execute(argparse.Namespace(command="dev-token", tenant=tenant_id,
    sub="private|owner", role="admin", minutes=720))
with admin_session() as session:
    session.execute(text("SELECT pg_advisory_xact_lock(72942003)"))
    session.execute(text("SELECT set_config('app.tenant_id', :tid, true)"),
        {{"tid": str(tenant_id)}})
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        session.add(Tenant(id=tenant_id, name="Private Job Search",
            pack_key="job_search", default_locale="es"))
        session.flush()
    elif tenant.pack_key != "job_search" or tenant.name != "Private Job Search":
        raise RuntimeError("Private tenant identity is already in use")
    owner = session.scalar(select(User).where(User.tenant_id == tenant_id,
        User.auth0_sub == "private|owner"))
    if owner is None:
        session.add(User(tenant_id=tenant_id, auth0_sub="private|owner",
            email="owner@example.com", role="admin"))
    elif owner.role != "admin":
        raise RuntimeError("Private owner must be an admin")
print(token)
'''


def init() -> None:
    directory = ROOT / "PRIVATE"
    directory.mkdir(exist_ok=True)
    path = directory / ".env"
    if path.exists():
        return
    passwords = {key: secrets.token_hex(32) for key in ("POSTGRES", "OWNER", "APP")}
    replacements = {
        "APP_ENV": "dev",
        "DATABASE_URL": f"postgresql+psycopg://nexo_app:{passwords['APP']}@localhost:5433/nexo",
        "MIGRATION_DATABASE_URL": (
            f"postgresql+psycopg://nexo_owner:{passwords['OWNER']}@localhost:5433/nexo"
        ),
        "AUTH0_DOMAIN": "",
        "AUTH0_AUDIENCE": "",
        "DEV_KEYS_DIR": "PRIVATE/.dev-keys",
        "CORS_ORIGINS": '["http://localhost:5174"]',
        "ANTHROPIC_API_KEY": "",
        "VITE_API_URL": "http://localhost:8001",
        "VITE_AUTH0_DOMAIN": "",
        "VITE_AUTH0_CLIENT_ID": "",
        "VITE_AUTH0_AUDIENCE": "",
        **{f"NEXO_{key}_PASSWORD": value for key, value in passwords.items()},
    }
    lines = []
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        key = line.partition("=")[0]
        if key in replacements:
            lines.append(f"{key}={replacements.pop(key)}")
        else:
            lines.append(line)
    lines.extend(f"{key}={value}" for key, value in replacements.items())
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


def compose(*arguments: str) -> subprocess.CompletedProcess:
    path = ROOT / "PRIVATE/.env"
    if not path.is_file():
        raise ValueError("Run python scripts/private_instance.py init first")
    # Compose otherwise gives shell variables precedence over --env-file.
    keys = {line.partition("=")[0].strip().upper() for line in
            path.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")}
    keys |= {"APP_ENV", "DATABASE_URL", "MIGRATION_DATABASE_URL", "CORS_ORIGINS", "DEV_KEYS_DIR"}
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in keys and not key.upper().startswith(
               ("COMPOSE_", "NEXO_", "VITE_", "ANTHROPIC_", "AUTH0_"))}
    return subprocess.run([
        "docker", "compose", "--env-file", str(path),
        "-f", str(ROOT / "docker-compose.private-instance.yml"), *arguments,
    ], cwd=ROOT, env=env, capture_output=True, text=True, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "up", "token"))
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            init()
            print(ROOT / "PRIVATE/.env")
        elif args.command == "up":
            compose("up", "--build", "-d")
            print("Private instance: http://localhost:5174 (API: http://localhost:8001)")
        else:
            result = compose("exec", "-T", "api", "python", "-c", TOKEN_PROGRAM)
            token = result.stdout.strip()
            if not token or "\n" in token:
                raise ValueError("Unexpected token command output")
            path = ROOT / "PRIVATE/token.txt"
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
                           "w", encoding="utf-8") as file:
                file.write(token + "\n")
            print(path)
    except subprocess.CalledProcessError:
        # Docker/SQL errors can contain credentials or private data.
        parser.error("Private compose command failed; check Docker and private configuration")
    except OSError:
        parser.error("Cannot access private files or Docker")
    except ValueError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
