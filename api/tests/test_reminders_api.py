from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.activities.models import Activity
from app.audit.models import AuditEntry
from app.contacts.models import Contact
from app.db import admin_session, tenant_session
from app.deals.models import Deal
from app.reminders.models import Reminder
from app.tenancy.models import Tenant

TODAY = date(2026, 12, 9)
NOW = datetime(2026, 12, 10, 2, tzinfo=UTC)
ROOT = "/api/v1/reminders"


def reminder(tenant_id, **values):
    with tenant_session(tenant_id) as session:
        row = Reminder(
            tenant_id=tenant_id,
            dedupe_key=str(uuid4()),
            **{"kind": "task_due", "due_on": TODAY, **values},
        )
        session.add(row)
        session.flush()
        return row.id


@pytest.fixture
def clock(monkeypatch, tenant_a):
    from app.reminders import service

    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    with admin_session() as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(tenant_a)},
        )
        session.get(Tenant, tenant_a).timezone = "America/Argentina/Buenos_Aires"


def test_list_shape_order_labels_and_count(client, user_a, user_b, auth, clock):
    with tenant_session(user_a.tenant_id) as session:
        contact = Contact(
            tenant_id=user_a.tenant_id, first_name="Demo", last_name="Person"
        )
        session.add(contact)
        session.flush()
        deal = Deal(
            tenant_id=user_a.tenant_id,
            contact_id=contact.id,
            title="Demo deal",
            amount_cents=0,
            stage_key="quoted",
        )
        session.add(deal)
        session.flush()
        task = Activity(
            tenant_id=user_a.tenant_id,
            contact_id=contact.id,
            type="task",
            body="x" * 250,
            author_user_id=user_a.id,
        )
        session.add(task)
        session.flush()
        cid, did, aid = contact.id, deal.id, task.id
    late = reminder(
        user_a.tenant_id,
        activity_id=aid,
        contact_id=cid,
        due_on=TODAY + timedelta(days=1),
    )
    early = reminder(user_a.tenant_id, kind="rule", rule_key="quote_stale", deal_id=did)
    reminder(user_a.tenant_id, status="done")
    reminder(user_a.tenant_id, status="resolved")
    reminder(user_a.tenant_id, kind="digest", body="Demo digest")
    reminder(user_b.tenant_id)
    response = client.get(ROOT, headers=auth(user_a))
    assert response.status_code == 200
    result = response.json()
    assert result["today"] == TODAY.isoformat()
    assert [r["id"] for r in result["items"]] == [str(early), str(late)]
    rule, task = result["items"]
    assert rule == {
        "id": str(early),
        "kind": "rule",
        "rule_key": "quote_stale",
        "label": {"en": "Quote with no follow-up", "es": "Cotización sin seguimiento"},
        "due_on": TODAY.isoformat(),
        "status": "open",
        "snoozed_until": None,
        "deal": {"id": str(did), "title": "Demo deal"},
        "contact": {"id": str(cid), "name": "Demo Person"},
        "task_body": None,
    }
    assert task["label"] is None
    assert task["task_body"] == "x" * 200
    assert client.get(ROOT + "/count", headers=auth(user_a)).json() == {"open": 2}


def test_snooze_visibility_and_expiry(client, user_a, auth, clock, monkeypatch):
    from app.reminders import service

    rid = reminder(user_a.tenant_id)
    response = client.post(
        f"{ROOT}/{rid}/snooze", headers=auth(user_a), json={"days": 3}
    )
    assert response.status_code == 200
    assert response.json()["snoozed_until"] == "2026-12-12"
    assert client.get(ROOT, headers=auth(user_a)).json()["items"] == []
    assert client.get(ROOT + "/count", headers=auth(user_a)).json() == {"open": 0}
    assert (
        len(
            client.get(ROOT + "?include_snoozed=true", headers=auth(user_a)).json()[
                "items"
            ]
        )
        == 1
    )
    monkeypatch.setattr(service, "utc_now", lambda: NOW + timedelta(days=3))
    assert len(client.get(ROOT, headers=auth(user_a)).json()["items"]) == 1


def test_mutations_and_audit(client, user_a, auth, clock):
    rid = reminder(user_a.tenant_id)
    headers = auth(user_a)
    assert (
        client.post(
            f"{ROOT}/{rid}/snooze", headers=headers, json={"days": 1}
        ).status_code
        == 200
    )
    assert client.post(f"{ROOT}/{rid}/done", headers=headers).status_code == 200
    assert client.post(f"{ROOT}/{rid}/done", headers=headers).status_code == 409
    assert (
        client.post(
            f"{ROOT}/{rid}/snooze", headers=headers, json={"days": 7}
        ).status_code
        == 409
    )
    with tenant_session(user_a.tenant_id) as session:
        row = session.get(Reminder, rid)
        assert row.status == "done"
        assert row.done_at == NOW
        assert row.done_by_user_id == user_a.id
        entries = session.scalars(
            select(AuditEntry).where(AuditEntry.entity_id == rid)
        ).all()
        assert {e.action for e in entries} == {"done", "snooze"}
        assert all(e.actor_user_id == user_a.id for e in entries)


@pytest.mark.parametrize("action,body", [("done", None), ("snooze", {"days": 3})])
def test_write_permissions_and_unknown_ids(
    client, user_a, user_b, viewer_a, auth, action, body
):
    rid = reminder(user_a.tenant_id)
    kwargs = {"json": body} if body else {}
    for headers, target, status in [
        (auth(user_b), rid, 404),
        (auth(user_a), uuid4(), 404),
        (auth(viewer_a), rid, 403),
        (auth(user_a, permissions=[]), rid, 403),
        ({}, rid, 401),
    ]:
        assert (
            client.post(
                f"{ROOT}/{target}/{action}", headers=headers, **kwargs
            ).status_code
            == status
        )


@pytest.mark.parametrize("days", [2, 0, -1, 8, True, "3", 3.5])
def test_invalid_snooze(client, user_a, auth, days):
    rid = reminder(user_a.tenant_id)
    assert (
        client.post(
            f"{ROOT}/{rid}/snooze", headers=auth(user_a), json={"days": days}
        ).status_code
        == 422
    )


def test_deleted_targets_are_null(client, user_a, auth):
    with tenant_session(user_a.tenant_id) as session:
        contact = Contact(
            tenant_id=user_a.tenant_id,
            first_name="Demo",
            last_name="Deleted",
            deleted_at=NOW,
        )
        session.add(contact)
        session.flush()
        deal = Deal(
            tenant_id=user_a.tenant_id,
            contact_id=contact.id,
            title="Deleted",
            amount_cents=0,
            stage_key="quoted",
            deleted_at=NOW,
        )
        session.add(deal)
        session.flush()
        cid, did = contact.id, deal.id
    reminder(user_a.tenant_id, kind="rule", deal_id=did, contact_id=cid)
    result = client.get(ROOT, headers=auth(user_a)).json()["items"][0]
    assert result["deal"] is None
    assert result["contact"] is None


def test_digest_latest_and_read_permissions(client, user_a, user_b, viewer_a, auth):
    for path in [ROOT, ROOT + "/count", ROOT + "/digest"]:
        assert client.get(path).status_code == 401
        assert client.get(path, headers=auth(user_a, permissions=[])).status_code == 403
        assert client.get(path, headers=auth(viewer_a)).status_code == 200
    assert client.get(ROOT + "/digest", headers=auth(user_a)).json() is None
    reminder(
        user_a.tenant_id,
        kind="digest",
        body="Earlier",
        due_on=TODAY - timedelta(days=1),
    )
    reminder(
        user_a.tenant_id, kind="digest", body="Latest", provider="fake", model="fake-v1"
    )
    reminder(
        user_b.tenant_id,
        kind="digest",
        body="Other tenant",
        due_on=TODAY + timedelta(days=1),
    )
    assert client.get(ROOT + "/digest", headers=auth(user_a)).json() == {
        "date": TODAY.isoformat(),
        "body": "Latest",
        "provider": "fake",
        "model": "fake-v1",
    }


def test_audit_failure_rolls_back(client, user_a, auth, monkeypatch):
    from app.reminders import service

    rid = reminder(user_a.tenant_id)

    def fail(*args, **kwargs):
        raise RuntimeError("Audit unavailable")

    monkeypatch.setattr(service, "record", fail)
    for action, body in [("done", None), ("snooze", {"days": 1})]:
        with pytest.raises(RuntimeError, match="Audit unavailable"):
            client.post(f"{ROOT}/{rid}/{action}", headers=auth(user_a), json=body)
        with tenant_session(user_a.tenant_id) as session:
            row = session.get(Reminder, rid)
            assert row.status == "open"
            assert row.snoozed_until is None


def test_list_limit_and_created_at_order(client, user_a, auth):
    with tenant_session(user_a.tenant_id) as session:
        rows = [
            Reminder(
                tenant_id=user_a.tenant_id,
                dedupe_key=f"limit:{i}",
                kind="task_due",
                due_on=TODAY,
                created_at=NOW + timedelta(seconds=i),
            )
            for i in range(502)
        ]
        session.add_all(rows)
        session.flush()
        expected = [str(row.id) for row in rows[:500]]
    assert [
        row["id"] for row in client.get(ROOT, headers=auth(user_a)).json()["items"]
    ] == expected
    assert client.get(ROOT + "/count", headers=auth(user_a)).json() == {"open": 502}
