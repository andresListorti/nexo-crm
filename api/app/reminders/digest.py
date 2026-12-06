"""Build and persist the daily read-only digest in the caller's tenant session."""

import logging
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.activities.models import Activity
from app.ai.prompts import DIGEST_PROMPT_VERSION
from app.ai.providers import AIProvider
from app.ai.schemas import DigestContext, DigestItem, DigestOut
from app.audit.service import record_system
from app.contacts.models import Contact
from app.deals.models import Deal
from app.packs.models import Pack
from app.reminders.models import Reminder
from app.tenancy.models import Tenant

logger = logging.getLogger(__name__)


def build_context(
    session: Session, tenant: Tenant, pack: Pack, today: date, now: datetime
) -> DigestContext:
    language = tenant.default_locale
    rules = {rule.key: rule for rule in pack.reminders}
    reminders = session.execute(
        select(Reminder, Deal, Contact, Activity)
        .outerjoin(Deal, Deal.id == Reminder.deal_id)
        .outerjoin(Contact, Contact.id == Reminder.contact_id)
        .outerjoin(Activity, Activity.id == Reminder.activity_id)
        .where(
            Reminder.tenant_id == tenant.id,
            Reminder.status == "open",
            Reminder.kind.in_(["task_due", "rule"]),
        )
        .order_by(Reminder.due_on, Reminder.created_at, Reminder.id)
        .limit(20)
    ).all()
    items = []
    for reminder, deal, contact, activity in reminders:
        rule = rules.get(reminder.rule_key)
        label = (
            getattr(rule.label, language)
            if rule
            else ("Tarea por vencer" if language == "es" else "Task due")
        )
        if activity is not None:
            label = f"{label}: {activity.body[:200]}"
        target = (
            deal.title
            if deal
            else (
                f"{contact.first_name} {contact.last_name}".strip() if contact else ""
            )
        )
        items.append(
            DigestItem(
                label=label,
                target=target,
                due_on=reminder.due_on,
                overdue=reminder.due_on < today,
            )
        )
    start = datetime.combine(today, time.min, tzinfo=ZoneInfo(tenant.timezone))
    changes = session.execute(
        select(Deal.title, Activity.body)
        .join(Deal, Deal.id == Activity.deal_id)
        .join(Contact, Contact.id == Deal.contact_id)
        .where(
            Activity.tenant_id == tenant.id,
            Activity.type == "stage_change",
            Activity.created_at >= start,
            Activity.created_at <= now,
            Deal.deleted_at.is_(None),
            Contact.deleted_at.is_(None),
        )
        .order_by(Activity.created_at.desc(), Activity.id)
        .limit(10)
    ).all()
    return DigestContext(
        language=language,
        pack_key=pack.key,
        today=today,
        items=items,
        moved_deals=[f"{title}: {body}" for title, body in changes],
    )


def create_digest(
    session: Session,
    tenant: Tenant,
    pack: Pack,
    today: date,
    now: datetime,
    provider: AIProvider,
) -> bool:
    key = f"digest:{today}"
    if (
        session.scalar(
            select(Reminder.id).where(
                Reminder.tenant_id == tenant.id, Reminder.dedupe_key == key
            )
        )
        is not None
    ):
        return False
    ctx = build_context(session, tenant, pack, today, now)
    # Keep provider exceptions outside database writes: a failed call cannot
    # poison the transaction containing successfully reconciled reminders.
    try:
        output = provider.digest(ctx)
        body = DigestOut.model_validate(output.model_dump()).body
    except Exception:  # noqa: BLE001 -- provider boundary must preserve rule writes
        logger.warning("Daily digest provider unavailable; will retry on the next scan")
        return False
    inserted_id = session.scalar(
        insert(Reminder)
        .values(
            tenant_id=tenant.id,
            kind="digest",
            due_on=today,
            dedupe_key=key,
            body=body,
            provider=provider.name,
            model=provider.model,
        )
        .on_conflict_do_nothing(index_elements=["tenant_id", "dedupe_key"])
        .returning(Reminder.id)
    )
    if inserted_id is None:
        return False
    record_system(
        session,
        tenant.id,
        "create",
        "reminder",
        inserted_id,
        {
            "provider": provider.name,
            "model": provider.model,
            "prompt_version": DIGEST_PROMPT_VERSION,
        },
    )
    return True
