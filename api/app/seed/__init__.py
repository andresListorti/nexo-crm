"""Transactional operator-only demo seeding, using models directly."""

from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import delete, text

from app.activities.models import Activity
from app.ai.models import AISuggestion
from app.ai.providers.fake import FakeProvider
from app.audit.models import AuditEntry
from app.companies.models import Company
from app.config import get_settings
from app.consent.models import Consent
from app.contacts.models import Contact
from app.db import admin_session
from app.deals.models import Deal
from app.packs.loader import get_pack, validate_custom
from app.reminders.engine import scan_tenant
from app.reminders.models import Reminder
from app.seed import insurance_fl, law_intake
from app.tenancy.models import Tenant, User

DATASETS = (insurance_fl, law_intake)


def admin_sub(dataset):
    return f"demo|{dataset.PACK_KEY}|admin"


def seed_demo(*, reset=False):
    if get_settings().app_env == "prod":
        raise ValueError("Development commands are disabled in prod")
    now = datetime.now(UTC)
    with admin_session() as session:
        # Serialize seed/reset operations so concurrent invocations are idempotent.
        session.execute(text("SELECT pg_advisory_xact_lock(72942002)"))
        for dataset in DATASETS:
            tenant_id = UUID(dataset.TENANT_ID)
            session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": str(tenant_id)},
            )
            tenant = session.get(Tenant, tenant_id)
            if tenant is not None:
                if tenant.name != dataset.NAME or tenant.pack_key != dataset.PACK_KEY:
                    raise ValueError("Reserved demo tenant ID belongs to another tenant")
                if not reset:
                    continue
                # Owner-only reset, limited to reserved demo IDs; never TRUNCATE.
                for model in (
                    Reminder, AISuggestion, Activity, Consent, AuditEntry,
                    Deal, Contact, Company, User,
                ):
                    session.execute(delete(model).where(model.tenant_id == tenant_id))
                session.delete(tenant)
                session.flush()
            session.add(Tenant(
                id=tenant_id, name=dataset.NAME, pack_key=dataset.PACK_KEY,
                default_locale=dataset.LOCALE,
            ))
            session.flush()
            _populate(session, dataset, tenant_id, now)
    # Scan after the seed transaction commits so the app role can see the data.
    # Demo tenants only: a fake digest must never land in a real tenant.
    for dataset in DATASETS:
        scan_tenant(UUID(dataset.TENANT_ID), now, FakeProvider())


def _populate(session, dataset, tenant_id, now):
    pack = get_pack(dataset.PACK_KEY)
    today = now.astimezone(ZoneInfo("America/New_York")).date()
    users = []
    for role in ("admin", "agent"):
        user = User(
            id=uuid4(), tenant_id=tenant_id, role=role,
            auth0_sub=f"demo|{dataset.PACK_KEY}|{role}",
            email=f"{dataset.PACK_KEY}-{role}@example.com",
        )
        session.add(user)
        users.append(user)
    companies = []
    for index in range(dataset.COMPANY_COUNT):
        company = Company(
            id=uuid4(), tenant_id=tenant_id,
            name=f"Miami {dataset.LAST_NAMES[index % len(dataset.LAST_NAMES)]} Household {index + 1} (Demo)",
            website="https://example.com", custom=validate_custom(pack, "company", {}),
        )
        session.add(company)
        companies.append(company)
    session.flush()
    contacts = []
    for index in range(dataset.CONTACT_COUNT):
        contact = Contact(
            id=uuid4(), tenant_id=tenant_id,
            company_id=companies[index % len(companies)].id if companies else None,
            first_name=dataset.FIRST_NAMES[index % len(dataset.FIRST_NAMES)],
            last_name=f"{dataset.LAST_NAMES[index // len(dataset.FIRST_NAMES)]} (Demo)",
            email=f"{dataset.PACK_KEY}-contact-{index + 1}@example.com",
            preferred_language="es" if index % 2 == 0 else "en",
            custom=validate_custom(pack, "contact", dataset.contact_custom(index)),
        )
        session.add(contact)
        contacts.append(contact)
    session.flush()
    deals = []
    for index in range(dataset.DEAL_COUNT):
        contact = contacts[index % len(contacts)]
        stage = pack.pipeline[index % len(pack.pipeline)]
        outcome = "won" if stage.is_won else "lost" if stage.is_lost else None
        deal = Deal(
            id=uuid4(), tenant_id=tenant_id, contact_id=contact.id,
            company_id=contact.company_id, title=dataset.deal_title(index),
            stage_key=stage.key, amount_cents=75000 + index * 12500, currency="USD",
            owner_user_id=users[index % 2].id,
            expected_close=today + timedelta(days=index + 7),
            custom=validate_custom(pack, "deal", dataset.deal_custom(index, today)),
            created_at=now - timedelta(days=6),
            outcome=outcome, closed_at=now - timedelta(days=1) if outcome else None,
        )
        session.add(deal)
        deals.append(deal)
    session.flush()
    # Include grants, revocations, and absent channel consent, with ordered history.
    for index, contact in enumerate(contacts):
        for channel in ("call", "email"):
            session.add(Consent(
                tenant_id=tenant_id, contact_id=contact.id, channel=channel,
                status="granted", source="fictional-demo",
                captured_at=now - timedelta(days=3), captured_by=users[0].id,
            ))
            if index % 3 == 1:
                session.add(Consent(
                    tenant_id=tenant_id, contact_id=contact.id, channel=channel,
                    status="revoked", source="fictional-demo",
                    captured_at=now - timedelta(days=2), captured_by=users[0].id,
                ))
    bodies = {
        "en": ("Demo intake notes", "Demo follow-up call", "Demo coverage summary", "Review demo documents"),
        "es": ("Notas de admisión de demo", "Llamada de seguimiento de demo", "Resumen de demo", "Revisá los documentos de demo"),
    }
    for index in range(dataset.ACTIVITY_COUNT):
        deal = deals[index % len(deals)]
        contact_index = index % len(deals)
        contact = contacts[contact_index]
        kind = ("note", "call", "email", "task")[index % 4]
        reminder_tasks = (3, 6, 7) if dataset.PACK_KEY == "law_intake" else (3, 7, 11)
        demo_due = None
        if index in reminder_tasks:
            kind = "task"
            # Local noon keeps dates stable across DST and UTC day boundaries.
            due_on = today + timedelta(days=reminder_tasks.index(index) - 2)
            demo_due = datetime.combine(due_on, time(12), ZoneInfo("America/New_York"))
        idle_stage = "quoted" if dataset.PACK_KEY == "insurance_fl" else "consult"
        session.add(Activity(
            tenant_id=tenant_id, contact_id=None if index % 2 else contact.id,
            deal_id=deal.id, type=kind, body=bodies[contact.preferred_language][index % 4],
            author_user_id=users[index % 2].id,
            created_at=(now - timedelta(days=6) if deal.stage_key == idle_stage
                        else now - timedelta(hours=dataset.ACTIVITY_COUNT - index)),
            due_at=demo_due or (now + timedelta(days=1) if kind == "task" else None),
            done_at=(now if kind == "task" and index % 8 == 7
                     and index not in reminder_tasks else None),
            consent_warning=kind in ("call", "email") and contact_index % 3 == 1,
        ))
    session.flush()
