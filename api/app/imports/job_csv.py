"""Bounded job-search CSV import with safe diagnostics and per-row savepoints."""

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from itertools import islice
from pathlib import Path
from uuid import UUID

from pydantic import HttpUrl, TypeAdapter, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app.activities.repo import ActivityRepo
from app.activities.schemas import ActivityCreate
from app.activities.service import ActivityService
from app.audit.service import record
from app.auth.deps import Principal
from app.auth.roles import ROLE_PERMISSIONS
from app.companies.models import Company
from app.companies.repo import CompanyRepo
from app.companies.schemas import CompanyCreate
from app.contacts.repo import ContactRepo
from app.contacts.schemas import ContactCreate
from app.deals.models import Deal
from app.deals.repo import DealRepo
from app.deals.schemas import DealCreate
from app.deals.service import DealService
from app.packs.loader import CustomFieldError, get_pack, validate_custom
from app.tenancy.models import Tenant, User

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
REQUIRED = {"company", "role", "stage"}
COLUMNS = REQUIRED | {"source", "salary_range", "remote", "applied_on", "url",
                      "contact_name", "contact_email", "notes"}


@dataclass
class ImportReport:
    created_companies: int = 0
    created_contacts: int = 0
    created_deals: int = 0
    skipped: list[tuple[int, str]] = field(default_factory=list)


def read_job_csv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open("rb") as file:
            content = file.read(MAX_BYTES + 1)
    except OSError:
        raise ValueError("Cannot read CSV file") from None
    if len(content) > MAX_BYTES:
        raise ValueError("CSV file exceeds 5 MB")
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("CSV file must be UTF-8") from None
    previous_limit = csv.field_size_limit(MAX_BYTES)
    try:
        reader = csv.DictReader(io.StringIO(decoded, newline=""), strict=True)
        header = reader.fieldnames
        if (not header or not REQUIRED.issubset(header) or len(set(header)) != len(header)
                or not set(header).issubset(COLUMNS)):
            raise ValueError("Invalid CSV header; company, role and stage are required")
        rows = list(islice(reader, MAX_ROWS + 1))
    except csv.Error:
        raise ValueError("Malformed CSV file") from None
    finally:
        csv.field_size_limit(previous_limit)
    if len(rows) > MAX_ROWS:
        raise ValueError("CSV file exceeds 5000 rows")
    return rows


def _validated(row, pack):
    if any(key not in COLUMNS or not isinstance(value, str) for key, value in row.items()):
        raise ValueError("invalid columns")
    values = {key: value.strip() for key, value in row.items()}
    for key in ("company", "role", "stage"):
        if not values.get(key):
            raise ValueError(f"missing {key}")
    if values["stage"] not in {stage.key for stage in pack.pipeline}:
        raise ValueError("invalid stage")
    try:
        company = CompanyCreate(name=values["company"])
    except ValidationError:
        raise ValueError("invalid company") from None
    custom = {key: values[key] for key in ("role", "source", "salary_range") if values.get(key)}
    remote = values.get("remote", "").lower()
    if remote:
        if remote not in {"true", "false", "yes", "no", "sí", "si"}:
            raise ValueError("invalid remote")
        custom["remote"] = remote in {"true", "yes", "sí", "si"}
    try:
        custom = validate_custom(pack, "deal", custom)
    except CustomFieldError as exc:
        raise ValueError(f"invalid {exc.field}") from None
    if values.get("url"):
        try:
            TypeAdapter(HttpUrl).validate_python(values["url"])
        except ValidationError:
            raise ValueError("invalid url") from None
    if values.get("applied_on"):
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", values["applied_on"]):
                raise ValueError
            date.fromisoformat(values["applied_on"])
        except ValueError:
            raise ValueError("invalid applied_on") from None
    name = values.get("contact_name", "")
    first, _, last = name.partition(" ") if name else ("Hiring", " ", "Team")
    try:
        contact = ContactCreate(first_name=first, last_name=last.strip() or "Team",
                                email=values.get("contact_email") or None)
    except ValidationError:
        raise ValueError("invalid contact") from None
    body = "\n".join(
        f"{label}: {values[key]}" if label else values[key]
        for key, label in (("notes", ""), ("url", "URL"), ("applied_on", "Applied on"))
        if values.get(key)
    )
    if len(body) > 10000:
        raise ValueError("invalid note")
    return values, company, contact, custom, body


def import_job_csv(
    session: Session, tenant_id: UUID, rows: Iterable[dict[str, str]], dry_run: bool,
) -> ImportReport:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None or tenant.pack_key != "job_search":
        raise ValueError("CSV import requires a job_search tenant")
    data = list(islice(rows, MAX_ROWS + 1))
    if len(data) > MAX_ROWS:
        raise ValueError("CSV file exceeds 5000 rows")
    # Serialize imports for this tenant, including duplicate detection.
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                    {"key": f"job-csv:{tenant_id}"})
    owner = session.scalar(select(User).where(
        User.tenant_id == tenant_id, User.role == "admin",
    ).order_by(User.id))
    if owner is None:
        raise ValueError("CSV import requires a tenant admin user")
    principal = Principal(owner.auth0_sub, owner.id, tenant_id, "admin",
                          frozenset(ROLE_PERMISSIONS["admin"]))
    pack = get_pack("job_search")
    report = ImportReport()
    # A savepoint preserves the caller's transaction and tenant setting on dry run.
    transaction = session.begin_nested()
    try:
        for number, row in enumerate(data, 2):
            try:
                with session.begin_nested():
                    values, company_data, contact_data, custom, body = _validated(row, pack)
                    company = session.scalar(select(Company).where(
                        Company.tenant_id == tenant_id, Company.deleted_at.is_(None),
                        func.lower(Company.name) == values["company"].lower(),
                    ).order_by(Company.id))
                    if company is not None and session.scalar(select(Deal.id).where(
                        Deal.tenant_id == tenant_id, Deal.company_id == company.id,
                        Deal.deleted_at.is_(None),
                        func.lower(Deal.custom["role"].astext) == values["role"].lower(),
                    ).limit(1)) is not None:
                        raise ValueError("duplicate")
                    new_company = company is None
                    if new_company:
                        company = CompanyRepo(session, tenant_id).create(company_data)
                        record(session, principal, "create", "company", company.id,
                               company_data.model_dump(mode="json"))
                    contact_data.company_id = company.id
                    contact = ContactRepo(session, tenant_id).create(contact_data)
                    record(session, principal, "create", "contact", contact.id,
                           contact_data.model_dump(mode="json"))
                    try:
                        deal_data = DealCreate(
                            contact_id=contact.id, company_id=company.id,
                            title=f"{values['role']} — {company.name}", amount_cents=0,
                            stage_key=values["stage"], custom=custom, owner_user_id=owner.id,
                        )
                    except ValidationError:
                        raise ValueError("invalid deal") from None
                    deal = DealService(DealRepo(session, tenant_id), principal).create(deal_data)
                    if body:
                        ActivityService(ActivityRepo(session, tenant_id), principal).create(
                            ActivityCreate(type="note", deal_id=deal.id, body=body),
                        )
                report.created_companies += int(new_company)
                report.created_contacts += 1
                report.created_deals += 1
            except (DataError, IntegrityError):
                report.skipped.append((number, "invalid record"))
            except ValueError as exc:
                report.skipped.append((number, str(exc)))
        if dry_run:
            transaction.rollback()
        else:
            transaction.commit()
    except BaseException:
        transaction.rollback()
        raise
    return report
