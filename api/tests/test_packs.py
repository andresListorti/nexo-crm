from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text

from app.db import admin_session
from app.main import create_app
from app.packs.loader import CustomFieldError, get_pack, load_packs, validate_custom
from app.packs.models import Pack
from app.tenancy.models import Tenant


def test_three_bilingual_packs_load_and_are_cached():
    packs = load_packs()
    assert set(packs) == {"insurance_fl", "law_intake", "job_search"}
    assert load_packs() is packs
    for key, pack in packs.items():
        assert get_pack(key) is pack
        assert pack.key == key
        assert pack.name.en and pack.name.es
        assert any(stage.is_won for stage in pack.pipeline)
        assert any(stage.is_lost for stage in pack.pipeline)
        assert all(stage.label.en and stage.label.es for stage in pack.pipeline)
        assert all(
            field.label.en and field.label.es
            for fields in pack.fields.values()
            for field in fields
        )
    with pytest.raises(KeyError):
        get_pack("missing")


@pytest.mark.parametrize("invalid", ["duplicate", "no_won", "no_lost", "enum_options"])
def test_pack_schema_rejects_invalid_configuration(invalid):
    data = get_pack("insurance_fl").model_dump()
    if invalid == "duplicate":
        data["pipeline"].append(data["pipeline"][0].copy())
    elif invalid in {"no_won", "no_lost"}:
        for stage in data["pipeline"]:
            stage["is_won" if invalid == "no_won" else "is_lost"] = False
    else:
        data["fields"]["deal"][0]["options"] = []
    with pytest.raises(ValidationError):
        Pack.model_validate(data)


def test_loader_rejects_invalid_yaml_pack(tmp_path, monkeypatch):
    import yaml

    from app.packs import loader

    data = get_pack("insurance_fl").model_dump()
    data["pipeline"].append(data["pipeline"][0].copy())
    (tmp_path / "insurance_fl.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setattr(loader, "__file__", str(tmp_path / "loader.py"))
    load_packs.cache_clear()
    try:
        with pytest.raises(ValidationError, match="stage"):
            load_packs()
    finally:
        load_packs.cache_clear()


def test_startup_loads_and_rejects_invalid_packs(auth_settings, monkeypatch):
    from app.packs import router

    def invalid_packs():
        raise ValueError("Invalid pack")

    monkeypatch.setattr(router, "load_packs", invalid_packs)
    with (
        pytest.raises(ValueError, match="Invalid pack"),
        TestClient(create_app(auth_settings)),
    ):
        pass


@pytest.mark.parametrize(
    "key,entity,data,field",
    [
        ("insurance_fl", "contact", {"unknown": 1}, "unknown"),
        ("insurance_fl", "contact", {"county": 1}, "county"),
        ("insurance_fl", "contact", {"county": None}, "county"),
        ("insurance_fl", "deal", {}, "renewal_date"),
        ("insurance_fl", "deal", {"renewal_date": "2027-02-30"}, "renewal_date"),
        ("insurance_fl", "deal", {"renewal_date": 123}, "renewal_date"),
        (
            "insurance_fl",
            "deal",
            {"renewal_date": datetime(2027, 1, 1)},
            "renewal_date",
        ),
        (
            "insurance_fl",
            "deal",
            {"policy_type": "boat", "renewal_date": "2027-01-01"},
            "policy_type",
        ),
        ("job_search", "deal", {"role": "Engineer", "remote": "true"}, "remote"),
        ("job_search", "deal", {"role": "Engineer", "remote": 1}, "remote"),
        ("law_intake", "contact", {"county": "Miami-Dade"}, "county"),
    ],
)
def test_invalid_custom_fields_report_field(key, entity, data, field):
    with pytest.raises(CustomFieldError) as error:
        validate_custom(get_pack(key), entity, data)
    assert error.value.field == field
    assert error.value.message


def test_custom_values_are_normalized_without_mutating_input():
    data = {"renewal_date": date(2027, 1, 2), "policy_type": "auto", "carrier": "Demo"}
    result = validate_custom(get_pack("insurance_fl"), "deal", data)
    assert result == {**data, "renewal_date": "2027-01-02"}
    assert isinstance(data["renewal_date"], date)
    assert validate_custom(get_pack("insurance_fl"), "deal", result) == result
    assert validate_custom(get_pack("insurance_fl"), "company", {}) == {}
    assert validate_custom(
        get_pack("job_search"), "deal", {"role": "Engineer", "remote": False}
    ) == {"role": "Engineer", "remote": False}


@pytest.mark.parametrize(
    "value,valid",
    [
        (1, True),
        (1.5, True),
        (True, False),
        ("1", False),
        (float("nan"), False),
        (float("inf"), False),
    ],
)
def test_number_fields_are_finite_numbers(value, valid):
    data = get_pack("job_search").model_dump()
    data["fields"]["company"] = [
        {"key": "size", "type": "number", "label": {"en": "Size", "es": "Tamaño"}}
    ]
    pack = Pack.model_validate(data)
    if valid:
        assert validate_custom(pack, "company", {"size": value}) == {"size": value}
    else:
        with pytest.raises(CustomFieldError) as error:
            validate_custom(pack, "company", {"size": value})
        assert error.value.field == "size"


@pytest.mark.parametrize("role_fixture", ["user_a", "viewer_a"])
def test_endpoint_returns_authenticated_tenant_pack(
    client, request, role_fixture, user_b, auth
):
    user = request.getfixturevalue(role_fixture)
    with admin_session() as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(user_b.tenant_id)},
        )
        session.get(Tenant, user_b.tenant_id).pack_key = "law_intake"
    assert client.get("/api/v1/pack").status_code == 401
    response = client.get("/api/v1/pack", headers=auth(user, permissions=[]))
    assert response.status_code == 200
    assert response.json() == get_pack("insurance_fl").model_dump(mode="json")
    response = client.get(
        "/api/v1/pack?tenant_id=" + str(user.tenant_id), headers=auth(user_b)
    )
    assert response.status_code == 200
    assert response.json() == get_pack("law_intake").model_dump(mode="json")


@pytest.mark.parametrize("invalid", ["both", "neither", "partial", "non_date", "unknown_field", "unknown_stage", "duplicate", "reserved"])
def test_reminder_rules_reject_invalid_configuration(invalid):
    data = get_pack("insurance_fl").model_dump()
    rule = {"key": "renewal", "label": {"en": "Renewal", "es": "Renovación"},
            "date_field": "renewal_date", "days_before": 30}
    if invalid == "both":
        rule["idle_days"] = 5
    elif invalid == "neither":
        rule.pop("date_field")
        rule.pop("days_before")
    elif invalid == "partial":
        rule.pop("days_before")
    elif invalid == "non_date":
        rule["date_field"] = "policy_type"
    elif invalid == "unknown_field":
        rule["date_field"] = "missing"
    elif invalid == "unknown_stage":
        rule["stages"] = ["missing"]
    elif invalid == "reserved":
        rule["key"] = "task_due"
    data["reminders"] = [rule, rule.copy()] if invalid == "duplicate" else [rule]
    with pytest.raises(ValidationError):
        Pack.model_validate(data)


def test_shipped_reminder_rules_and_active_stages():
    from app.packs.models import ReminderRule, active_stages

    expected = {"insurance_fl": {"renewal_soon", "quote_stale"},
                "job_search": {"follow_up", "interview_soon"},
                "law_intake": {"consult_stale"}}
    for key, rules in expected.items():
        pack = get_pack(key)
        assert {rule.key for rule in pack.reminders} == rules
        for rule in pack.reminders:
            assert active_stages(pack, rule) == set(rule.stages)
    pack = get_pack("insurance_fl")
    rule = ReminderRule(key="idle", label={"en": "Idle", "es": "Inactivo"}, idle_days=1)
    assert active_stages(pack, rule) == {
        stage.key for stage in pack.pipeline if not stage.is_won and not stage.is_lost
    }
