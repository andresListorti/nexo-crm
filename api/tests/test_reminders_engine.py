from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import select, text

from app.activities.models import Activity
from app.ai.providers import AIError
from app.ai.providers.fake import FakeProvider
from app.audit.models import AuditEntry
from app.contacts.models import Contact
from app.db import admin_session, tenant_session
from app.deals.models import Deal
from app.reminders.engine import scan_all, scan_tenant, tenant_ids
from app.reminders.models import Reminder
from app.tenancy.models import Tenant

NOW = datetime(2026, 12, 10, 15, tzinfo=UTC)


@pytest.fixture
def data(tenant_a, user_a):
    with admin_session() as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(tenant_a)},
        )
        tenant = session.get(Tenant, tenant_a)
        tenant.timezone = "America/Argentina/Buenos_Aires"
        tenant.default_locale = "es"
    with tenant_session(tenant_a) as session:
        contact = Contact(tenant_id=tenant_a, first_name="Demo", last_name="Person")
        session.add(contact)
        session.flush()
        deal = Deal(
            tenant_id=tenant_a,
            contact_id=contact.id,
            title="Demo policy",
            amount_cents=0,
            stage_key="new",
            created_at=NOW,
        )
        session.add(deal)
        session.flush()
        return tenant_a, user_a.id, contact.id, deal.id


def task(data, due=NOW, **values):
    tid, uid, cid, did = data
    with tenant_session(tid) as session:
        row = Activity(
            tenant_id=tid,
            author_user_id=uid,
            contact_id=cid,
            deal_id=did,
            type="task",
            body="Demo task",
            due_at=due,
            created_at=NOW,
            **values,
        )
        session.add(row)
        session.flush()
        return row.id


def rows(tid):
    with tenant_session(tid) as session:
        result = session.scalars(select(Reminder).order_by(Reminder.dedupe_key)).all()
        session.expunge_all()
        return result


def edit(data, model, id, **values):
    with tenant_session(data[0]) as session:
        row = session.get(model, id)
        for key, value in values.items():
            setattr(row, key, value)


def test_task_due_creates_reminder(data):
    aid = task(data)
    assert scan_tenant(data[0], NOW, None).created == 1
    (row,) = rows(data[0])
    assert (row.kind, row.due_on, row.activity_id) == ("task_due", NOW.date(), aid)
    assert row.dedupe_key == f"task:{aid}:2026-12-10"
    with tenant_session(data[0]) as session:
        entry = session.scalars(select(AuditEntry)).one()
        assert entry.actor_user_id is None
        assert entry.action == "create"
        assert entry.entity_id == row.id
        assert entry.diff == {"kind": "task_due", "rule_key": None}


def test_task_beyond_horizon_ignored(data):
    task(data, NOW + timedelta(days=8))
    task(data, None)
    assert scan_tenant(data[0], NOW, None).created == 0


def test_today_uses_tenant_timezone(data):
    task(data, datetime(2026, 12, 10, 3, tzinfo=UTC))  # midnight local
    captured = []

    class Capture(FakeProvider):
        def digest(self, ctx):
            captured.append(ctx)
            return super().digest(ctx)

    for now in (
        datetime(2026, 12, 9, 23, tzinfo=UTC),
        datetime(2026, 12, 10, 2, tzinfo=UTC),
    ):
        captured.clear()
        scan_tenant(data[0], now, Capture())
        assert next(r for r in rows(data[0]) if r.kind == "task_due").due_on == date(
            2026, 12, 10
        )
        # At 23:00Z the digest is for the 9th; at 02:00Z that same digest exists.
        if captured:
            assert captured[0].today == date(2026, 12, 9)
            assert captured[0].items[0].overdue is False
    assert [r.due_on for r in rows(data[0]) if r.kind == "digest"] == [
        date(2026, 12, 9)
    ]


def test_renewal_rule_window(data):
    edit(data, Deal, data[3], stage_key="bound", custom={"renewal_date": "2027-01-09"})
    assert scan_tenant(data[0], NOW - timedelta(days=1), None).created == 0
    assert scan_tenant(data[0], NOW, None).created == 1
    result = scan_tenant(data[0], NOW + timedelta(days=38), None)
    assert result.created == 0
    assert result.resolved == 1
    assert rows(data[0])[0].due_on == date(2027, 1, 9)


def test_idle_rule(data):
    edit(data, Deal, data[3], stage_key="quoted", created_at=NOW - timedelta(days=20))
    aid = task(data, None)
    edit(data, Activity, aid, created_at=NOW - timedelta(days=4))
    assert scan_tenant(data[0], NOW, None).created == 0
    edit(data, Activity, aid, created_at=NOW - timedelta(days=5))
    assert scan_tenant(data[0], NOW, None).created == 1
    assert rows(data[0])[0].dedupe_key.endswith(":2026-12-05")
    task(data, None)
    assert scan_tenant(data[0], NOW, None).resolved == 1
    assert rows(data[0])[0].status == "resolved"


def test_idle_falls_back_to_deal_creation(data):
    edit(data, Deal, data[3], stage_key="quoted", created_at=NOW - timedelta(days=5))
    assert scan_tenant(data[0], NOW, None).created == 1


@pytest.mark.parametrize(
    "custom",
    [
        {},
        {"renewal_date": None},
        {"renewal_date": "soon"},
        {"renewal_date": 123},
        {"renewal_date": "2026-02-30"},
    ],
)
def test_bad_custom_date_is_skipped(data, custom):
    edit(data, Deal, data[3], stage_key="bound", custom=custom)
    assert scan_tenant(data[0], NOW, None).created == 0


@pytest.mark.parametrize("value", ["0001-01-01", "9999-12-31"])
def test_extreme_custom_dates_outside_window_are_skipped(data, value):
    edit(data, Deal, data[3], stage_key="bound", custom={"renewal_date": value})
    assert scan_tenant(data[0], NOW, None).created == 0


@pytest.mark.parametrize("target", [Deal, Contact])
def test_deleted_deal_resolves_reminder(data, target):
    task(data)
    edit(data, Deal, data[3], stage_key="bound", custom={"renewal_date": "2026-12-10"})
    assert scan_tenant(data[0], NOW, None).created == 2
    edit(data, target, data[3] if target is Deal else data[2], deleted_at=NOW)
    assert scan_tenant(data[0], NOW, None).resolved == 2
    assert all(r.status == "resolved" for r in rows(data[0]))
    with tenant_session(data[0]) as session:
        entries = session.scalars(
            select(AuditEntry).where(AuditEntry.action == "resolve")
        ).all()
        assert len(entries) == 2
        assert all(e.actor_user_id is None for e in entries)


def test_done_task_resolves(data):
    aid = task(data)
    scan_tenant(data[0], NOW, None)
    edit(data, Activity, aid, done_at=NOW)
    assert scan_tenant(data[0], NOW, None).resolved == 1


def test_done_reminder_not_recreated(data):
    aid = task(data)
    scan_tenant(data[0], NOW, None)
    edit(data, Reminder, rows(data[0])[0].id, status="done", done_at=NOW)
    assert scan_tenant(data[0], NOW, None).created == 0
    edit(data, Activity, aid, done_at=NOW)
    assert scan_tenant(data[0], NOW, None).resolved == 0
    (row,) = rows(data[0])
    assert row.status == "done"


def test_scan_is_idempotent(data):
    task(data)
    assert scan_tenant(data[0], NOW, None).created == 1
    assert scan_tenant(data[0], NOW, None).created == 0
    assert len(rows(data[0])) == 1
    with tenant_session(data[0]) as session:
        assert len(session.scalars(select(AuditEntry)).all()) == 1


def test_concurrent_scans_do_not_duplicate(data):
    task(data)
    barrier = Barrier(2)

    class Concurrent(FakeProvider):
        def digest(self, ctx):
            return super().digest(ctx)

    def scan():
        barrier.wait(timeout=10)
        return scan_tenant(data[0], NOW, Concurrent())

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: scan(), range(2)))
    assert sum(r.created for r in results) == 1
    assert sum(r.digest for r in results) == 1
    assert len(rows(data[0])) == 2
    with tenant_session(data[0]) as session:
        assert len(session.scalars(select(AuditEntry)).all()) == 2


def test_scan_isolated_per_tenant(data, tenant_b):
    task(data)
    assert scan_tenant(tenant_b, NOW, None).created == 0
    assert rows(data[0]) == []
    assert scan_tenant(data[0], NOW, None).created == 1
    assert rows(tenant_b) == []


def test_digest_once_after_8am(data):
    morning = NOW.replace(hour=11, minute=0)
    provider = FakeProvider()
    assert not scan_tenant(data[0], morning - timedelta(minutes=1), provider).digest
    assert scan_tenant(data[0], morning, provider).digest
    assert not scan_tenant(data[0], morning, provider).digest
    (row,) = rows(data[0])
    assert row.dedupe_key == "digest:2026-12-10"
    assert row.provider == "fake"
    assert row.model == "fake-v1"
    assert len(row.body) <= 1500


def test_digest_audit_has_no_text(data):
    scan_tenant(data[0], NOW, FakeProvider())
    with tenant_session(data[0]) as session:
        entry = session.scalars(select(AuditEntry)).one()
        assert entry.actor_user_id is None
        assert entry.diff == {
            "provider": "fake",
            "model": "fake-v1",
            "prompt_version": "digest-v1",
        }


@pytest.mark.parametrize(
    "error",
    [AIError("private provider details"), RuntimeError("private provider details")],
)
def test_digest_failure_keeps_other_reminders(data, caplog, error):
    class Broken(FakeProvider):
        def digest(self, ctx):
            raise error

    task(data)
    edit(data, Deal, data[3], stage_key="bound", custom={"renewal_date": "2026-12-10"})
    result = scan_tenant(data[0], NOW, Broken())
    assert result.created == 2
    assert result.digest is False
    assert {r.kind for r in rows(data[0])} == {"task_due", "rule"}
    assert "private provider details" not in caplog.text
    assert str(data[0]) not in caplog.text
    assert "WARNING" in caplog.text
    assert scan_tenant(data[0], NOW, FakeProvider()).digest


def test_digest_context_bounds_and_language(data):
    for day in range(25):
        task(data, NOW - timedelta(days=day))
    with tenant_session(data[0]) as session:
        for hour in range(12):
            session.add(
                Activity(
                    tenant_id=data[0],
                    author_user_id=data[1],
                    deal_id=data[3],
                    type="stage_change",
                    body="new → quoted",
                    created_at=NOW - timedelta(hours=hour),
                )
            )
        session.add(
            Activity(
                tenant_id=data[0],
                author_user_id=data[1],
                deal_id=data[3],
                type="stage_change",
                body="previous day → ignored",
                created_at=NOW.replace(hour=2),  # still the previous local day
            )
        )
    captured = []

    class Capture(FakeProvider):
        def digest(self, ctx):
            captured.append(ctx)
            return super().digest(ctx)

    assert scan_tenant(data[0], NOW, Capture()).digest
    (ctx,) = captured
    assert ctx.language == "es"
    assert ctx.pack_key == "insurance_fl"
    assert len(ctx.items) == 20
    assert all(i.overdue for i in ctx.items)
    assert all(i.target == "Demo policy" for i in ctx.items)
    assert ctx.moved_deals == ["Demo policy: new → quoted"] * 10


def test_scan_all_covers_every_tenant(data, tenant_b):
    task(data)
    assert set(tenant_ids()) == {data[0], tenant_b}
    result = scan_all(NOW, None)
    assert set(result) == {data[0], tenant_b}
    assert result[data[0]].created == 1
    assert result[tenant_b].created == 0
