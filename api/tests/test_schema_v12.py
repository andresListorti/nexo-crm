from datetime import date

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db import admin_session, app_engine, tenant_session
from app.tenancy.models import Tenant


def test_reminder_schema(tenant_a):
    from app.reminders.models import Reminder

    with admin_session() as session:
        schema = inspect(session.connection())
        columns = {column["name"] for column in schema.get_columns("reminders")}
        assert set(Reminder.__table__.columns.keys()) == columns
        assert {"tenant_id", "dedupe_key"} in [
            set(c["column_names"]) for c in schema.get_unique_constraints("reminders")
        ]
        assert ["tenant_id", "status", "due_on"] in [
            c["column_names"] for c in schema.get_indexes("reminders")
        ]
        assert {tuple(c["constrained_columns"]) for c in schema.get_foreign_keys("reminders")} >= {
            ("tenant_id", "deal_id"), ("tenant_id", "contact_id"), ("tenant_id", "activity_id")
        }
    with tenant_session(tenant_a) as session:
        assert session.get(Tenant, tenant_a).timezone == "America/New_York"
        reminder = Reminder(tenant_id=tenant_a, kind="task_due", due_on=date(2026, 12, 5),
                            dedupe_key="task:test")
        session.add(reminder)
        session.flush()
        assert reminder.status == "open"
        assert reminder.created_at.tzinfo and reminder.updated_at.tzinfo
    with pytest.raises(IntegrityError), tenant_session(tenant_a) as session:
        session.add(Reminder(tenant_id=tenant_a, kind="task_due", due_on=date(2026, 12, 5),
                             dedupe_key="task:test"))


def test_tenant_ids_function_and_permissions(tenant_a, tenant_b):
    with app_engine().connect() as connection:
        assert connection.scalars(text("SELECT * FROM nexo_tenant_ids()")).all() == sorted(
            [tenant_a, tenant_b]
        )
        row = connection.execute(text(
            "SELECT prosecdef, provolatile, proconfig, pg_get_userbyid(proowner) "
            "FROM pg_proc WHERE oid = 'nexo_tenant_ids()'::regprocedure"
        )).one()
        assert tuple(row) == (True, "s", ["search_path=public"], "nexo_owner")
        assert not connection.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM pg_proc p, aclexplode(p.proacl) a "
            "WHERE p.oid = 'nexo_tenant_ids()'::regprocedure AND a.grantee = 0)"
        ))
        assert not connection.scalar(text(
            "SELECT has_table_privilege(current_user, 'reminders', 'DELETE')"
        ))
        assert connection.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'reminders'::regclass"
        )).one() == (True, True)
    with pytest.raises(DBAPIError) as error, tenant_session(tenant_a) as session:
        session.execute(text("UPDATE tenants SET timezone = 'Europe/Madrid'"))
    assert error.value.orig.sqlstate == "42501"


@pytest.mark.parametrize("values", [
    {"kind": "invalid"}, {"status": "invalid"}, {"body": "x" * 4001},
    {"kind": "rule", "body": "Digest text"},
])
def test_reminder_check_constraints(tenant_a, values):
    from app.reminders.models import Reminder

    with pytest.raises(IntegrityError) as error, tenant_session(tenant_a) as session:
        session.add(Reminder(**({"tenant_id": tenant_a, "kind": "digest",
                                "due_on": date(2026, 12, 5), "dedupe_key": "test"} | values)))
    assert error.value.orig.sqlstate == "23514"
