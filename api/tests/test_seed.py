import pytest
from sqlalchemy import select

from app.activities.models import Activity
from app.ai.models import AISuggestion
from app.auth.tokens import TENANT_CLAIM, verify_token
from app.companies.models import Company
from app.consent.models import Consent
from app.contacts.models import Contact
from app.db import tenant_session
from app.deals.models import Deal
from app.packs.loader import get_pack, validate_custom
from app.tenancy.models import Tenant, User
from tests.test_cli import run_cli

DEMO_IDS = (
    "6c4297af-a20d-522b-90e5-4209f076fc01",
    "6c4297af-a20d-522b-90e5-4209f076fc02",
)


def snapshot():
    from uuid import UUID

    result = {}
    for value in DEMO_IDS:
        with tenant_session(UUID(value)) as session:
            result[value] = {
                model.__tablename__: [
                    {column.name: getattr(row, column.name) for column in model.__table__.columns}
                    for row in session.scalars(select(model).order_by(model.id))
                ]
                for model in (Tenant, User, Company, Contact, Deal, Consent, Activity)
            }
    return result


def test_seed_counts_valid_data_tokens_and_idempotency(auth_settings, client):
    result = run_cli("seed-demo", settings=auth_settings)
    assert result.returncode == 0, result.stderr
    data = snapshot()
    for value, counts in zip(DEMO_IDS, ((30, 10, 20, 40), (8, 0, 4, 8)), strict=True):
        rows = data[value]
        tenant = rows["tenants"][0]
        pack = get_pack(tenant["pack_key"])
        assert tuple(len(rows[key]) for key in ("contacts", "companies", "deals", "activities")) == counts
        assert sorted(row["role"] for row in rows["users"]) == ["admin", "agent"]
        assert sum(row["preferred_language"] == "es" for row in rows["contacts"]) == counts[0] // 2
        assert {row["stage_key"] for row in rows["deals"]} == {stage.key for stage in pack.pipeline}
        stages = {stage.key: stage for stage in pack.pipeline}
        for deal in rows["deals"]:
            stage = stages[deal["stage_key"]]
            expected = "won" if stage.is_won else "lost" if stage.is_lost else None
            assert deal["outcome"] == expected
            assert (deal["closed_at"] is not None) == (expected is not None)
        for table, entity in (("companies", "company"), ("contacts", "contact"), ("deals", "deal")):
            for row in rows[table]:
                assert validate_custom(pack, entity, row["custom"]) == row["custom"]
        assert {row["status"] for row in rows["consents"]} == {"granted", "revoked"}
        assert {row["type"] for row in rows["activities"]} == {"note", "call", "email", "task"}
        assert {row["consent_warning"] for row in rows["activities"]} == {True, False}
        deals = {row["id"]: row for row in rows["deals"]}
        for activity in rows["activities"]:
            contact_id = activity["contact_id"] or deals[activity["deal_id"]]["contact_id"]
            history = [row for row in rows["consents"] if row["contact_id"] == contact_id
                       and row["channel"] == activity["type"]]
            latest = max(history, key=lambda row: row["captured_at"]) if history else None
            assert activity["consent_warning"] == (
                activity["type"] in ("call", "email")
                and (latest is None or latest["status"] != "granted")
            )
        for row in rows["contacts"] + rows["users"]:
            assert row["email"].endswith("@example.com")
        for row in rows["companies"]:
            assert row["website"] == "https://example.com"
    tokens = [line.split("Admin token: ")[1] for line in result.stdout.splitlines() if "Admin token: " in line]
    assert len(tokens) == 2
    for token in tokens:
        claims = verify_token(token, auth_settings)
        assert claims[TENANT_CLAIM] in DEMO_IDS
        assert client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    again = run_cli("seed-demo", settings=auth_settings)
    assert again.returncode == 0, again.stderr
    assert snapshot() == data


def test_reset_only_replaces_demo_data(auth_settings, user_a):
    assert run_cli("seed-demo", settings=auth_settings).returncode == 0
    before = snapshot()
    reset = run_cli("seed-demo", "--reset", settings=auth_settings)
    assert reset.returncode == 0, reset.stderr
    after = snapshot()
    for value in DEMO_IDS:
        assert {key: len(rows) for key, rows in before[value].items()} == {
            key: len(rows) for key, rows in after[value].items()
        }
        assert before[value]["contacts"] != after[value]["contacts"]
    with tenant_session(user_a.tenant_id) as session:
        assert session.get(User, user_a.id).email == user_a.email


@pytest.mark.parametrize("reset", [[], ["--reset"]])
def test_seed_refuses_prod(auth_settings, reset):
    result = run_cli(
        "seed-demo", *reset, settings=auth_settings, APP_ENV="prod",
        AUTH0_DOMAIN="test.auth0.example", AUTH0_AUDIENCE="https://api.test.example",
    )
    assert result.returncode != 0
    assert "disabled in prod" in result.stderr
    assert not result.stdout
    assert all(not rows["tenants"] for rows in snapshot().values())


def test_missing_signing_key_does_not_seed(auth_settings, tmp_path):
    settings = auth_settings.model_copy(update={"dev_keys_dir": tmp_path})
    result = run_cli("seed-demo", settings=settings)
    assert result.returncode != 0
    assert "signing key" in result.stderr
    assert not result.stdout
    assert all(not rows["tenants"] for rows in snapshot().values())


def test_seed_failure_rolls_back_both_tenants(auth_settings, monkeypatch):
    from app import seed

    original = seed.validate_custom

    def fail_law(pack, entity, data):
        if pack.key == "law_intake":
            raise ValueError("Simulated invalid law dataset")
        return original(pack, entity, data)

    monkeypatch.setattr(seed, "validate_custom", fail_law)
    with pytest.raises(ValueError, match="Simulated invalid law dataset"):
        seed.seed_demo()
    assert all(not rows["tenants"] for rows in snapshot().values())


def test_seed_has_immediate_reminders(monkeypatch):
    from datetime import UTC, datetime
    from uuid import UUID
    from zoneinfo import ZoneInfo

    from app import seed
    from app.reminders.models import Reminder

    # Keep the daily digest assertion independent of the wall-clock hour.
    now = datetime(2026, 12, 5, 18, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(seed, "datetime", Clock)
    scanned = []
    real_scan = seed.scan_tenant

    def spy(tenant_id, *args):
        scanned.append(tenant_id)
        return real_scan(tenant_id, *args)

    monkeypatch.setattr(seed, "scan_tenant", spy)
    seed.seed_demo()
    assert set(scanned) == {UUID(value) for value in DEMO_IDS}
    for value in DEMO_IDS:
        with tenant_session(UUID(value)) as session:
            tenant = session.get(Tenant, UUID(value))
            today = now.astimezone(ZoneInfo(tenant.timezone)).date()
            rows = session.scalars(select(Reminder).where(Reminder.status == "open")).all()
            assert {row.kind for row in rows} == {"task_due", "rule", "digest"}
            tasks = [row for row in rows if row.kind == "task_due"]
            assert sum(row.due_on < today for row in tasks) == 2
            assert sum(row.due_on == today for row in tasks) == 1
            assert all(row.provider == "fake" for row in rows if row.kind == "digest")
    # Reset must remove reminders before their referenced tasks/deals/users.
    seed.seed_demo(reset=True)


def test_reset_removes_ai_suggestions():
    from uuid import UUID

    from app import seed

    seed.seed_demo()
    tenant_id = UUID(next(iter(DEMO_IDS)))
    with tenant_session(tenant_id) as session:
        activity = session.scalars(select(Activity).where(Activity.contact_id.is_not(None))).first()
        user = session.scalars(select(User)).first()
        session.add(AISuggestion(
            tenant_id=tenant_id, contact_id=activity.contact_id, kind="summary",
            input_hash="0" * 64, output={}, provider="fake", model="fake",
            prompt_version="test", created_by=user.id, activity_id=activity.id,
        ))
    seed.seed_demo(reset=True)
    with tenant_session(tenant_id) as session:
        assert session.scalars(select(AISuggestion)).all() == []
