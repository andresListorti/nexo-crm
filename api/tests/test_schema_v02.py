from datetime import UTC, datetime

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.activities.models import Activity
from app.audit.models import AuditEntry
from app.companies.models import Company
from app.consent.models import Consent
from app.contacts.models import Contact
from app.db import admin_session, app_engine, tenant_session
from app.deals.models import Deal

MODELS = (Deal, Activity, Consent, AuditEntry)


def insert_record(session, model, tenant_id, user_id, **overrides):
    contact = Contact(tenant_id=tenant_id, first_name="Demo", last_name="Contact")
    session.add(contact)
    session.flush()
    values = {
        Deal: {
            "contact_id": contact.id,
            "title": "Demo deal",
            "amount_cents": 100,
            "stage_key": "new",
        },
        Activity: {
            "contact_id": contact.id,
            "type": "note",
            "body": "Demo note",
            "author_user_id": user_id,
        },
        Consent: {
            "contact_id": contact.id,
            "channel": "call",
            "status": "granted",
            "source": "Demo",
            "captured_by": user_id,
        },
        AuditEntry: {
            "actor_user_id": user_id,
            "action": "create",
            "entity": "contact",
            "entity_id": contact.id,
            "diff": {},
        },
    }[model]
    record = model(tenant_id=tenant_id, **(values | overrides))
    session.add(record)
    session.flush()
    return record


@pytest.mark.parametrize("model", MODELS)
def test_new_tables_rls(model, user_a, tenant_b):
    with tenant_session(user_a.tenant_id) as session:
        record = insert_record(session, model, user_a.tenant_id, user_a.id)
        assert record.id and record.created_at.tzinfo and record.updated_at.tzinfo
        values = {
            column.name: getattr(record, column.name)
            for column in model.__table__.columns
            if column.name != "id"
        }
    with tenant_session(tenant_b) as session:
        assert session.scalars(select(model)).all() == []
    with app_engine().connect() as connection:
        assert connection.scalar(select(text("count(*)")).select_from(model)) == 0
    with tenant_session(user_a.tenant_id) as session:
        assert len(session.scalars(select(model)).all()) == 1
    with pytest.raises(DBAPIError) as error, tenant_session(tenant_b) as session:
        session.add(model(**values))
        session.flush()
    assert error.value.orig.sqlstate == "42501"


@pytest.mark.parametrize("table", ["consents", "audit_log"])
@pytest.mark.parametrize("operation", ["UPDATE", "DELETE"])
def test_append_only_permissions(table, operation, user_a):
    model = Consent if table == "consents" else AuditEntry
    with tenant_session(user_a.tenant_id) as session:
        insert_record(session, model, user_a.tenant_id, user_a.id)
    statement = (
        f"UPDATE {table} SET updated_at = now()"
        if operation == "UPDATE"
        else f"DELETE FROM {table}"
    )
    with (
        pytest.raises(DBAPIError) as error,
        tenant_session(user_a.tenant_id) as session,
    ):
        session.execute(text(statement))
    assert error.value.orig.sqlstate == "42501"


def test_new_table_security_and_indexes():
    indexes = {
        "deals": ["tenant_id", "stage_key"],
        "activities": ["tenant_id", "contact_id", "created_at"],
        "consents": ["tenant_id", "contact_id", "channel", "captured_at"],
        "audit_log": ["tenant_id", "at"],
    }
    with admin_session() as session:
        schema = inspect(session.connection())
        for table, columns in indexes.items():
            assert any(i["column_names"] == columns for i in schema.get_indexes(table))
            flags = session.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE oid = to_regclass(:table)"
                ),
                {"table": table},
            ).one()
            assert tuple(flags) == (True, True)
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM pg_policies "
                        "WHERE tablename = :table AND policyname = 'tenant_isolation'"
                    ),
                    {"table": table},
                )
                == 1
            )


@pytest.mark.parametrize(
    "model,changes,constraint",
    [
        (Deal, {"amount_cents": -1}, "ck_deals_amount"),
        (Deal, {"currency": "usd"}, "ck_deals_currency"),
        (Deal, {"outcome": "open"}, "ck_deals_outcome"),
        (Activity, {"contact_id": None}, "ck_activities_target"),
        (Activity, {"type": "sms"}, "ck_activities_type"),
        (Activity, {"body": "x" * 10001}, "ck_activities_body"),
        (Consent, {"channel": "fax"}, "ck_consents_channel"),
        (Consent, {"status": "pending"}, "ck_consents_status"),
    ],
)
def test_database_checks(model, changes, constraint, user_a):
    with (
        pytest.raises(IntegrityError) as error,
        tenant_session(user_a.tenant_id) as session,
    ):
        insert_record(session, model, user_a.tenant_id, user_a.id, **changes)
    assert error.value.orig.sqlstate == "23514"
    assert error.value.orig.diag.constraint_name == constraint


@pytest.mark.parametrize(
    "model,field,target",
    [
        (Deal, "contact_id", Contact),
        (Deal, "company_id", Company),
        (Activity, "contact_id", Contact),
        (Activity, "deal_id", Deal),
        (Consent, "contact_id", Contact),
    ],
)
def test_cross_tenant_references_rejected(model, field, target, user_a, user_b):
    with tenant_session(user_b.tenant_id) as session:
        if target is Contact:
            other = Contact(
                tenant_id=user_b.tenant_id, first_name="Other", last_name="Demo"
            )
        elif target is Company:
            other = Company(tenant_id=user_b.tenant_id, name="Other demo")
        else:
            other = insert_record(session, Deal, user_b.tenant_id, user_b.id)
        session.add(other)
        session.flush()
        other_id = other.id
    with (
        pytest.raises(IntegrityError) as error,
        tenant_session(user_a.tenant_id) as session,
    ):
        insert_record(session, model, user_a.tenant_id, user_a.id, **{field: other_id})
    assert error.value.orig.sqlstate == "23503"


def test_defaults_and_deal_only_activity(user_a):
    with tenant_session(user_a.tenant_id) as session:
        deal = insert_record(session, Deal, user_a.tenant_id, user_a.id)
        assert deal.currency == "USD" and deal.custom == {}
        assert (
            deal.deleted_at is None and deal.closed_at is None and deal.outcome is None
        )
        activity = insert_record(
            session,
            Activity,
            user_a.tenant_id,
            user_a.id,
            contact_id=None,
            deal_id=deal.id,
        )
        assert activity.consent_warning is False
        consent = insert_record(session, Consent, user_a.tenant_id, user_a.id)
        audit = insert_record(session, AuditEntry, user_a.tenant_id, user_a.id)
        assert consent.captured_at.tzinfo and audit.at.tzinfo
        assert consent.captured_at <= datetime.now(UTC)
    assert Consent.__table__.c.updated_at.onupdate is None
    assert AuditEntry.__table__.c.updated_at.onupdate is None
