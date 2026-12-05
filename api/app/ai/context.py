from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activities.repo import ActivityRepo
from app.ai.schemas import ActivityBrief, ContactContext, DealBrief, Language
from app.companies.models import Company
from app.contacts.repo import ContactRepo
from app.deals.models import Deal
from app.packs.loader import get_pack
from app.tenancy.models import Tenant


def build_contact_context(
    session: Session,
    tenant_id: UUID,
    contact_id: UUID,
    locale: Language,
) -> ContactContext:
    contact = ContactRepo(session, tenant_id).get(contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    tenant = session.scalar(select(Tenant).where(Tenant.id == tenant_id))
    pack = get_pack(tenant.pack_key)
    labels = {stage.key: getattr(stage.label, locale) for stage in pack.pipeline}
    company = (
        session.scalar(
            select(Company).where(
                Company.tenant_id == tenant_id,
                Company.id == contact.company_id,
                Company.deleted_at.is_(None),
            )
        )
        if contact.company_id is not None
        else None
    )
    deals = session.scalars(
        select(Deal)
        .where(
            Deal.tenant_id == tenant_id,
            Deal.contact_id == contact_id,
            Deal.deleted_at.is_(None),
        )
        .order_by(Deal.created_at.desc(), Deal.id.desc())
    ).all()
    activities, _ = ActivityRepo(session, tenant_id).timeline(contact_id, 20, 0)
    return ContactContext(
        first_name=contact.first_name,
        last_name=contact.last_name,
        preferred_language=contact.preferred_language,
        company_name=company.name if company else None,
        pack_key=pack.key,
        custom=contact.custom,
        deals=[
            DealBrief(
                title=d.title,
                stage_label=labels[d.stage_key],
                amount_cents=d.amount_cents,
                currency=d.currency,
                outcome=d.outcome,
            )
            for d in deals
        ],
        recent_activities=[
            ActivityBrief(type=a.type, body=a.body, at=a.created_at) for a in activities
        ],
    )
