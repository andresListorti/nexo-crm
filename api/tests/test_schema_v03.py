import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from app.activities.models import Activity
from app.ai.models import AISuggestion
from app.contacts.models import Contact
from app.db import admin_session, app_engine, tenant_session
from app.deals.models import Deal  # noqa: F401 (Activity's referenced table)


def insert_suggestion(session, user, **overrides):
    contact = Contact(tenant_id=user.tenant_id, first_name="Demo", last_name="Contact")
    session.add(contact)
    session.flush()
    values = {
        "tenant_id": user.tenant_id,
        "contact_id": contact.id,
        "kind": "summary",
        "input_hash": "a" * 64,
        "output": {"summary": "Demo summary"},
        "provider": "fake",
        "model": "fake",
        "prompt_version": "2026-12-07.1",
        "created_by": user.id,
    }
    suggestion = AISuggestion(**(values | overrides))
    session.add(suggestion)
    session.flush()
    return suggestion


def test_ai_suggestions_rls_isolates_tenants(user_a, tenant_b):
    with tenant_session(user_a.tenant_id) as session:
        row = insert_suggestion(session, user_a)
        assert row.id and row.created_at.tzinfo and row.updated_at.tzinfo
        assert row.status == "proposed"
        assert row.output == {"summary": "Demo summary"}
        assert all(
            getattr(row, key) is None
            for key in (
                "channel",
                "language",
                "decided_by",
                "decided_at",
                "activity_id",
            )
        )
        values = {
            c.name: getattr(row, c.name)
            for c in row.__table__.columns
            if c.name != "id"
        }
    with tenant_session(tenant_b) as session:
        assert session.scalars(select(AISuggestion)).all() == []
    with app_engine().connect() as connection:
        assert (
            connection.scalar(select(text("count(*)")).select_from(AISuggestion)) == 0
        )
    with tenant_session(user_a.tenant_id) as session:
        assert len(session.scalars(select(AISuggestion)).all()) == 1
        row = session.scalar(select(AISuggestion))
        row.status = "rejected"
    with pytest.raises(DBAPIError) as error, tenant_session(tenant_b) as session:
        session.add(AISuggestion(**values))
        session.flush()
    assert error.value.orig.sqlstate == "42501"


def test_ai_suggestions_app_role_cannot_delete(user_a):
    with tenant_session(user_a.tenant_id) as session:
        insert_suggestion(session, user_a)
    with (
        pytest.raises(ProgrammingError) as error,
        tenant_session(user_a.tenant_id) as session,
    ):
        session.execute(text("DELETE FROM ai_suggestions"))
    assert error.value.orig.sqlstate == "42501"


@pytest.mark.parametrize(
    "field,value",
    [("kind", "poem"), ("status", "maybe"), ("channel", "fax"), ("language", "fr")],
)
def test_ai_suggestions_check_constraints(field, value, user_a):
    with (
        pytest.raises(IntegrityError) as error,
        tenant_session(user_a.tenant_id) as session,
    ):
        insert_suggestion(session, user_a, **{field: value})
    assert error.value.orig.sqlstate == "23514"
    assert error.value.orig.diag.constraint_name == f"ck_ai_suggestions_{field}"


def test_ai_suggestions_contact_fk_is_tenant_scoped(user_a, user_b):
    with tenant_session(user_b.tenant_id) as session:
        contact = Contact(
            tenant_id=user_b.tenant_id, first_name="Other", last_name="Contact"
        )
        session.add(contact)
        session.flush()
        contact_id = contact.id
    with (
        pytest.raises(IntegrityError) as error,
        tenant_session(user_a.tenant_id) as session,
    ):
        insert_suggestion(session, user_a, contact_id=contact_id)
    assert error.value.orig.sqlstate == "23503"


@pytest.mark.parametrize("field", ["created_by", "decided_by", "activity_id"])
def test_ai_suggestions_other_fks_are_tenant_scoped(field, user_a, user_b):
    target_id = user_b.id
    if field == "activity_id":
        with tenant_session(user_b.tenant_id) as session:
            contact = Contact(
                tenant_id=user_b.tenant_id, first_name="Other", last_name="Contact"
            )
            session.add(contact)
            session.flush()
            activity = Activity(
                tenant_id=user_b.tenant_id,
                contact_id=contact.id,
                type="note",
                body="Demo",
                author_user_id=user_b.id,
            )
            session.add(activity)
            session.flush()
            target_id = activity.id
    with (
        pytest.raises(IntegrityError) as error,
        tenant_session(user_a.tenant_id) as session,
    ):
        insert_suggestion(session, user_a, **{field: target_id})
    assert error.value.orig.sqlstate == "23503"


def test_ai_suggestions_security_and_indexes():
    with admin_session() as session:
        schema = inspect(session.connection())
        indexes = [i["column_names"] for i in schema.get_indexes("ai_suggestions")]
        assert ["tenant_id", "created_at"] in indexes
        assert ["tenant_id", "contact_id", "created_at"] in indexes
        assert tuple(
            session.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE oid = 'ai_suggestions'::regclass"
                )
            ).one()
        ) == (True, True)
        assert (
            session.scalar(
                text(
                    "SELECT count(*) FROM pg_policies WHERE tablename = 'ai_suggestions' "
                    "AND policyname = 'tenant_isolation'"
                )
            )
            == 1
        )
