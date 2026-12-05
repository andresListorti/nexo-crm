from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.companies.models import Company
from app.contacts.models import Contact
from app.db import Base, admin_session, app_engine, tenant_session
from app.reminders.models import Reminder
from app.tenancy.models import Tenant, User


def record(model, tenant_id, **values):
    fields = {
        Reminder: {"kind": "task_due", "due_on": date(2026, 12, 5), "dedupe_key": "task:test"},
        User: {"auth0_sub": "auth0|demo", "email": "demo@example.com", "role": "admin"},
        Company: {"name": "Demo company"},
        Contact: {"first_name": "Demo", "last_name": "Contact"},
    }
    return model(tenant_id=tenant_id, **(fields[model] | values))


@pytest.mark.parametrize("model", [User, Company, Contact, Reminder])
def test_rls_hides_other_tenant(tenant_a, tenant_b, model):
    with tenant_session(tenant_a) as session:
        session.add(record(model, tenant_a))
    with tenant_session(tenant_b) as session:
        assert session.scalars(select(model)).all() == []
    with tenant_session(tenant_a) as session:
        assert len(session.scalars(select(model)).all()) == 1


@pytest.mark.parametrize("model", [User, Company, Contact, Reminder])
def test_rls_blocks_insert_for_other_tenant(tenant_a, tenant_b, model):
    with pytest.raises(DBAPIError) as error, tenant_session(tenant_a) as session:
        session.add(record(model, tenant_b))
    assert error.value.orig.sqlstate == "42501"


@pytest.mark.parametrize("model", [User, Company, Contact, Reminder])
def test_no_tenant_setting_sees_nothing(tenant_a, model):
    with tenant_session(tenant_a) as session:
        session.add(record(model, tenant_a))
    with app_engine().connect() as connection:
        assert connection.scalar(select(text("count(*)")).select_from(model)) == 0


@pytest.mark.parametrize("model", [User, Company, Contact, Reminder])
def test_rls_blocks_tenant_reassignment(tenant_a, tenant_b, model):
    with tenant_session(tenant_a) as session:
        session.add(record(model, tenant_a))
    with pytest.raises(DBAPIError) as error, tenant_session(tenant_a) as session:
        session.execute(update(model).values(tenant_id=tenant_b))
    assert error.value.orig.sqlstate == "42501"


def test_tenants_only_read_own_row(tenant_a, tenant_b):
    with tenant_session(tenant_a) as session:
        assert [tenant.id for tenant in session.scalars(select(Tenant))] == [tenant_a]
    with app_engine().connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM tenants")) == 0


def test_app_role_and_table_security(db_setup):
    with app_engine().connect() as connection:
        role = connection.execute(
            text(
                "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
        assert tuple(role) == ("nexo_app", False, False)
        rows = connection.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity, "
                "pg_get_userbyid(relowner) AS owner FROM pg_class "
                "WHERE relnamespace = 'public'::regnamespace "
                "AND relname IN ('tenants', 'users', 'companies', 'contacts')"
            )
        ).all()
        assert len(rows) == 4
        for row in rows:
            assert row.relrowsecurity and row.relforcerowsecurity
            assert row.owner == "nexo_owner"
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                allowed = connection.scalar(
                    text(
                        "SELECT has_table_privilege(current_user, :table, :privilege)"
                    ),
                    {"table": row.relname, "privilege": privilege},
                )
                assert allowed == (
                    privilege == "SELECT"
                    or (row.relname != "tenants" and privilege in ("INSERT", "UPDATE"))
                )


def test_sessions_commit_rollback_and_clear_local_setting(tenant_a):
    with tenant_session(tenant_a) as session:
        session.add(Company(tenant_id=tenant_a, name="Committed"))
    with (
        pytest.raises(RuntimeError, match="abort"),
        tenant_session(tenant_a) as session,
    ):
        session.add(Company(tenant_id=tenant_a, name="Rolled back"))
        session.flush()
        raise RuntimeError("abort")
    with tenant_session(tenant_a) as session:
        assert session.scalars(select(Company.name)).all() == ["Committed"]
    with app_engine().connect() as connection:
        assert (
            connection.scalar(
                text("SELECT nullif(current_setting('app.tenant_id', true), '')")
            )
            is None
        )


def test_server_defaults_and_model_metadata(tenant_a):
    with tenant_session(tenant_a) as session:
        company_id = session.scalar(
            text(
                "INSERT INTO companies (tenant_id, name) VALUES (:tenant, 'Defaults') RETURNING id"
            ),
            {"tenant": tenant_a},
        )
        company = session.get(Company, company_id)
        assert company.id and company.created_at.tzinfo and company.updated_at.tzinfo
        assert company.custom == {} and company.deleted_at is None
        contact = record(Contact, tenant_a, company_id=company_id)
        session.add(contact)
        session.flush()
        assert contact.preferred_language == "en" and contact.custom == {}
    with admin_session() as session:
        schema = inspect(session.connection())
        for table in ("tenants", "users", "companies", "contacts"):
            columns = {column["name"] for column in schema.get_columns(table)}
            assert {"id", "created_at", "updated_at"} <= columns
            assert table in Base.metadata.tables
        for table in ("companies", "contacts"):
            assert any(
                index["column_names"] == ["tenant_id", "deleted_at"]
                for index in schema.get_indexes(table)
            )


def test_auth0_subject_unique_per_tenant(tenant_a, tenant_b):
    for tenant in (tenant_a, tenant_b):
        with tenant_session(tenant) as session:
            session.add(record(User, tenant))
    with pytest.raises(IntegrityError) as error, tenant_session(tenant_a) as session:
        session.add(record(User, tenant_a))
    assert error.value.orig.sqlstate == "23505"


def test_contact_company_foreign_key(tenant_a):
    with pytest.raises(IntegrityError) as error, tenant_session(tenant_a) as session:
        session.add(record(Contact, tenant_a, company_id=uuid4()))
    assert error.value.orig.sqlstate == "23503"


def test_contact_language_constraint(tenant_a):
    with pytest.raises(IntegrityError) as error, tenant_session(tenant_a) as session:
        session.add(record(Contact, tenant_a, preferred_language="fr"))
    assert error.value.orig.sqlstate == "23514"


def test_reminder_rejects_cross_tenant_deal(tenant_a, tenant_b):
    from app.deals.models import Deal

    with tenant_session(tenant_b) as session:
        contact = record(Contact, tenant_b)
        session.add(contact)
        session.flush()
        deal = Deal(tenant_id=tenant_b, contact_id=contact.id, title="Demo",
                    amount_cents=0, stage_key="quoted")
        session.add(deal)
        session.flush()
        deal_id = deal.id
    with pytest.raises(IntegrityError) as error, tenant_session(tenant_a) as session:
        session.add(record(Reminder, tenant_a, deal_id=deal_id))
    assert error.value.orig.sqlstate == "23503"
