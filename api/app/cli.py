"""Local operator commands: python -m app.cli --help."""

import argparse
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.auth.roles import ROLE_PERMISSIONS
from app.auth.tokens import DEV_AUDIENCE, DEV_ISSUER, TENANT_CLAIM
from app.config import get_settings
from app.db import admin_session, tenant_session
from app.tenancy.models import Tenant, User


def positive_minutes(value: str) -> int:
    minutes = int(value)
    if minutes < 1:
        raise argparse.ArgumentTypeError("minutes must be positive")
    return minutes


def iana_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise argparse.ArgumentTypeError("Invalid IANA timezone") from None
    if len(value) > 64:
        raise argparse.ArgumentTypeError("IANA timezone must be at most 64 characters")
    return value


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    keys = commands.add_parser("dev-keys", help="Generate local RSA signing keys")
    keys.add_argument("--force", action="store_true")
    demo = commands.add_parser("seed-demo", help="Create fictional bilingual demo tenants")
    demo.add_argument("--reset", action="store_true", help="Replace only the reserved demo tenants")
    reminders = commands.add_parser("run-reminders", help="Scan reminder inboxes synchronously")
    reminders.add_argument("--tenant", type=UUID)
    csv_import = commands.add_parser("import-csv", help="Import job-search applications")
    csv_import.add_argument("--tenant", type=UUID, required=True)
    csv_import.add_argument("--file", type=Path, required=True)
    csv_import.add_argument("--dry-run", action="store_true")
    tenant = commands.add_parser("create-tenant")
    tenant.add_argument("--name", required=True)
    tenant.add_argument("--pack", required=True)
    tenant.add_argument("--timezone", type=iana_timezone, default="America/New_York")
    tenant.add_argument("--locale", default="en", choices=("en", "es"))
    user = commands.add_parser("add-user")
    user.add_argument("--email", required=True)
    token = commands.add_parser("dev-token")
    token.add_argument("--minutes", type=positive_minutes, default=60)
    for command in (user, token):
        command.add_argument("--tenant", type=UUID, required=True)
        command.add_argument("--sub", required=True)
        command.add_argument("--role", choices=sorted(ROLE_PERMISSIONS), required=True)
    return root


def execute(args: argparse.Namespace) -> str:
    settings = get_settings()
    if args.command == "run-reminders":
        from app.ai.providers import get_provider
        from app.reminders.engine import scan_all, scan_tenant

        now = datetime.now(UTC)
        provider = get_provider(settings)
        results = (
            {args.tenant: scan_tenant(args.tenant, now, provider)}
            if args.tenant else scan_all(now, provider)
        )
        return "\n".join(
            f"{tenant}: created={result.created} resolved={result.resolved} "
            f"digest={int(result.digest)}"
            for tenant, result in results.items()
        )
    if args.command == "import-csv":
        from app.imports.job_csv import import_job_csv, read_job_csv

        rows = read_job_csv(args.file)
        with tenant_session(args.tenant) as session:
            report = import_job_csv(session, args.tenant, rows, args.dry_run)
        return "\n".join([
            f"created_companies: {report.created_companies}",
            f"created_contacts: {report.created_contacts}",
            f"created_deals: {report.created_deals}",
            *(f"row {number}: {reason}" for number, reason in report.skipped),
        ])
    if args.command == "seed-demo":
        if settings.app_env == "prod":
            raise ValueError("Development commands are disabled in prod")
        from app.seed import DATASETS, admin_sub, seed_demo

        # Validate signing keys before writing data; reuse the dev-token contract.
        tokens = [
            execute(argparse.Namespace(
                command="dev-token", tenant=UUID(dataset.TENANT_ID),
                sub=admin_sub(dataset), role="admin", minutes=60,
            ))
            for dataset in DATASETS
        ]
        seed_demo(reset=args.reset)
        return "\n".join(
            f"{dataset.NAME} [{dataset.TENANT_ID}]\nAdmin token: {token}"
            for dataset, token in zip(DATASETS, tokens, strict=True)
        )
    if args.command in {"dev-keys", "dev-token"} and settings.app_env == "prod":
        raise ValueError("Development commands are disabled in prod")

    if args.command == "dev-keys":
        directory = settings.dev_keys_dir
        private_path, public_path = directory / "private.pem", directory / "public.pem"
        if not args.force and (private_path.exists() or public_path.exists()):
            raise ValueError("Development keys already exist; use --force to overwrite")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        directory.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if args.force else os.O_EXCL)
        with os.fdopen(os.open(private_path, flags, 0o600), "wb") as private_file:
            private_file.write(key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ))
        with public_path.open("wb" if args.force else "xb") as public_file:
            public_file.write(key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ))
        return "Development keys generated"

    if args.command == "dev-token":
        now = datetime.now(UTC)
        try:
            return jwt.encode(
                {
                    "iss": DEV_ISSUER,
                    "aud": DEV_AUDIENCE,
                    "sub": args.sub,
                    TENANT_CLAIM: str(args.tenant),
                    "permissions": sorted(ROLE_PERMISSIONS[args.role]),
                    "iat": now,
                    "exp": now + timedelta(minutes=args.minutes),
                },
                (settings.dev_keys_dir / "private.pem").read_bytes(),
                algorithm="RS256",
            )
        except (OSError, ValueError, jwt.PyJWTError):
            raise ValueError("Cannot read or use development signing key") from None

    tenant_id = uuid4() if args.command == "create-tenant" else args.tenant
    with admin_session() as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(tenant_id)},
        )
        if args.command == "create-tenant":
            record = Tenant(
                id=tenant_id, name=args.name, pack_key=args.pack,
                default_locale=args.locale, timezone=args.timezone,
            )
        else:
            if session.get(Tenant, tenant_id) is None:
                raise ValueError("Tenant not found")
            record = User(
                tenant_id=tenant_id, auth0_sub=args.sub, email=args.email, role=args.role,
            )
        session.add(record)
        session.flush()
        record_id = record.id
    return str(record_id)


def main(argv: list[str] | None = None) -> int:
    root = parser()
    args = root.parse_args(argv)
    try:
        # Settings validation can contain input values; never render its exception.
        try:
            get_settings()
        except ValueError:
            root.error("Invalid application settings")
        output = execute(args)
    except SQLAlchemyError:
        root.error("Database operation failed; check configuration and existing records")
    except OSError:
        root.error("Cannot read or write development key files")
    except OverflowError:
        root.error("Token lifetime is too large")
    except ValueError as exc:
        root.error(str(exc))
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
