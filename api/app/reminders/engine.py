"""Tenant-scoped reminder reconciliation, independent of the job scheduler."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.activities.models import Activity
from app.ai.providers import AIProvider
from app.audit.service import record_system
from app.contacts.models import Contact
from app.db import app_engine, tenant_session
from app.deals.models import Deal
from app.packs.loader import get_pack
from app.packs.models import Pack, active_stages
from app.reminders.digest import create_digest
from app.reminders.models import Reminder
from app.tenancy.models import Tenant


@dataclass(frozen=True)
class ScanResult:
    created: int
    resolved: int
    digest: bool


def tenant_ids() -> list[UUID]:
    """Discover ids only, using the restricted app-role SQL function."""
    with app_engine().connect() as connection:
        return list(connection.scalars(text("SELECT * FROM nexo_tenant_ids()")))


def _wanted(
    session: Session, tenant: Tenant, pack: Pack, today: date, zone: ZoneInfo
) -> dict[str, dict]:
    # A deleted deal's contact also makes the deal ineligible for reminders.
    deals = session.scalars(
        select(Deal)
        .join(Contact, Contact.id == Deal.contact_id)
        .where(
            Deal.tenant_id == tenant.id,
            Deal.deleted_at.is_(None),
            Contact.deleted_at.is_(None),
        )
    ).all()
    deal_by_id = {deal.id: deal for deal in deals}
    contact_ids = set(
        session.scalars(
            select(Contact.id).where(
                Contact.tenant_id == tenant.id, Contact.deleted_at.is_(None)
            )
        )
    )
    wanted = {}
    tasks = session.scalars(
        select(Activity).where(
            Activity.tenant_id == tenant.id,
            Activity.type == "task",
            Activity.done_at.is_(None),
            Activity.due_at.is_not(None),
        )
    )
    for task in tasks:
        if task.deal_id is not None and task.deal_id not in deal_by_id:
            continue
        if task.contact_id is not None and task.contact_id not in contact_ids:
            continue
        due = task.due_at.astimezone(zone).date()
        if due <= today + timedelta(days=7):
            wanted[f"task:{task.id}:{due}"] = {
                "kind": "task_due",
                "rule_key": None,
                "activity_id": task.id,
                "deal_id": task.deal_id,
                "contact_id": task.contact_id,
                "due_on": due,
            }

    latest = dict(
        session.execute(
            select(Activity.deal_id, func.max(Activity.created_at))
            .where(Activity.tenant_id == tenant.id, Activity.deal_id.is_not(None))
            .group_by(Activity.deal_id)
        ).all()
    )
    for rule in pack.reminders:
        stages = active_stages(pack, rule)
        for deal in deals:
            if deal.stage_key not in stages:
                continue
            if rule.date_field is not None:
                value = deal.custom.get(rule.date_field)
                # Accept the same YYYY-MM-DD representation as custom validation.
                if not isinstance(value, str) or len(value) != 10:
                    continue
                try:
                    due = date.fromisoformat(value)
                except ValueError:
                    continue
                days_until_due = (due - today).days
                if not -7 <= days_until_due <= rule.days_before:
                    continue
                cause_date = due
            else:
                last = latest.get(deal.id, deal.created_at).astimezone(zone).date()
                due = last + timedelta(days=rule.idle_days)
                if due > today:
                    continue
                cause_date = last
            wanted[f"rule:{rule.key}:{deal.id}:{cause_date}"] = {
                "kind": "rule",
                "rule_key": rule.key,
                "deal_id": deal.id,
                "contact_id": deal.contact_id,
                "due_on": due,
            }
    return wanted


def scan_tenant(
    tenant_id: UUID, now: datetime, provider: AIProvider | None
) -> ScanResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    with tenant_session(tenant_id) as session:
        tenant = session.get(Tenant, tenant_id)
        if tenant is None:
            raise ValueError("Tenant not found")
        zone = ZoneInfo(tenant.timezone)
        local_now = now.astimezone(zone)
        today = local_now.date()
        pack = get_pack(tenant.pack_key)
        wanted = _wanted(session, tenant, pack, today, zone)
        created = 0
        for key, values in wanted.items():
            inserted_id = session.scalar(
                insert(Reminder)
                .values(tenant_id=tenant_id, dedupe_key=key, **values)
                .on_conflict_do_nothing(index_elements=["tenant_id", "dedupe_key"])
                .returning(Reminder.id)
            )
            if inserted_id is not None:
                created += 1
                record_system(
                    session,
                    tenant_id,
                    "create",
                    "reminder",
                    inserted_id,
                    {"kind": values["kind"], "rule_key": values["rule_key"]},
                )
        resolved = 0
        open_rows = session.scalars(
            select(Reminder).where(
                Reminder.tenant_id == tenant_id,
                Reminder.kind.in_(["task_due", "rule"]),
                Reminder.status == "open",
            )
        ).all()
        for reminder in open_rows:
            if reminder.dedupe_key not in wanted:
                reminder.status = "resolved"
                resolved += 1
                record_system(
                    session,
                    tenant_id,
                    "resolve",
                    "reminder",
                    reminder.id,
                    {"status": {"before": "open", "after": "resolved"}},
                )
        session.flush()
        digest = False
        if provider is not None and local_now.hour >= 8:
            digest = create_digest(session, tenant, pack, today, now, provider)
        return ScanResult(created=created, resolved=resolved, digest=digest)


def scan_all(now: datetime, provider: AIProvider | None) -> dict[UUID, ScanResult]:
    return {tid: scan_tenant(tid, now, provider) for tid in tenant_ids()}
