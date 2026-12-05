from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.activities.models import Activity
from app.audit.models import AuditEntry
from app.db import admin_session, tenant_session
from app.tenancy.models import Tenant
from tests.test_contacts import create_company, create_contact

URL = "/api/v1/deals"


def create_deal(client, headers, **values):
    contact_id = values.pop("contact_id", None)
    if contact_id is None:
        contact_id = create_contact(client, headers)["id"]
    response = client.post(
        URL,
        headers=headers,
        json={
            "contact_id": contact_id,
            "title": "Demo policy",
            "amount_cents": 1200,
            "stage_key": "new",
            "custom": {"renewal_date": "2027-01-01"},
            **values,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_crud_filters_and_audit(client, user_a, user_b, auth):
    headers = auth(user_a)
    company = create_company(client, headers)
    deal = create_deal(
        client,
        headers,
        company_id=company,
        owner_user_id=str(user_a.id),
        expected_close="2027-01-02",
    )
    path = f"{URL}/{deal['id']}"
    assert deal["currency"] == "USD" and deal["outcome"] is None
    assert client.get(path, headers=headers).json() == deal
    create_deal(client, headers, title="Other", stage_key="quoted")
    create_deal(client, auth(user_b))
    for params in [
        {"q": "POLICY"},
        {"stage_key": "new"},
        {"contact_id": deal["contact_id"]},
    ]:
        page = client.get(URL, headers=headers, params=params).json()
        assert page["total"] == 1 and page["items"] == [deal]
    page = client.get(URL, headers=headers, params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2 and len(page["items"]) == 1
    changed = client.patch(
        path,
        headers=headers,
        json={
            "title": "Updated",
            "company_id": None,
            "expected_close": None,
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["company_id"] is None
    assert client.patch(path, headers=headers, json={}).json() == changed.json()
    assert client.delete(path, headers=headers).status_code == 204
    for method in ("get", "patch", "delete", "post"):
        target = path + "/move" if method == "post" else path
        kwargs = {"json": {"stage_key": "new"}} if method in ("post", "patch") else {}
        assert (
            getattr(client, method)(target, headers=headers, **kwargs).status_code
            == 404
        )
    assert client.get(URL, headers=headers).json()["total"] == 1
    with tenant_session(user_a.tenant_id) as session:
        entries = session.scalars(
            select(AuditEntry)
            .where(AuditEntry.entity == "deal", AuditEntry.entity_id == deal["id"])
            .order_by(AuditEntry.at)
        ).all()
        assert [e.action for e in entries] == ["create", "update", "update", "delete"]
        assert entries[1].diff["title"] == {"before": "Demo policy", "after": "Updated"}


@pytest.mark.parametrize("missing", [False, True])
def test_bola(client, user_a, user_b, auth, missing):
    deal = create_deal(client, auth(user_a))
    path = f"{URL}/{uuid4() if missing else deal['id']}"
    for method, target, kwargs in [
        ("get", path, {}),
        ("patch", path, {"json": {"title": "Intrusion"}}),
        ("delete", path, {}),
        ("post", path + "/move", {"json": {"stage_key": "bound"}}),
    ]:
        assert (
            getattr(client, method)(target, headers=auth(user_b), **kwargs).status_code
            == 404
        )


@pytest.mark.parametrize("entity", ["contact", "company", "owner"])
def test_foreign_references_404(client, user_a, user_b, auth, entity):
    headers = auth(user_a)
    other = auth(user_b)
    key, value = {
        "contact": ("contact_id", create_contact(client, other)["id"]),
        "company": ("company_id", create_company(client, other)),
        "owner": ("owner_user_id", str(user_b.id)),
    }[entity]
    deal = create_deal(client, headers)
    body = {
        "contact_id": deal["contact_id"],
        "title": "Bad",
        "stage_key": "new",
        "amount_cents": 0,
        "custom": {"renewal_date": "2027-01-01"},
        key: value,
    }
    assert client.post(URL, headers=headers, json=body).status_code == 404
    assert (
        client.patch(
            f"{URL}/{deal['id']}", headers=headers, json={key: value}
        ).status_code
        == 404
    )


def test_stage_transitions_pipeline_and_history(client, user_a, user_b, auth):
    headers = auth(user_a)
    deal = create_deal(client, headers)
    create_deal(client, headers, amount_cents=300)
    create_deal(client, auth(user_b), amount_cents=999999)
    path = f"{URL}/{deal['id']}"
    for stage, outcome in [("bound", "won"), ("lost", "lost"), ("quoted", None)]:
        response = client.post(
            path + "/move", headers=headers, json={"stage_key": stage}
        )
        assert response.status_code == 200, response.text
        assert response.json()["outcome"] == outcome
        assert bool(response.json()["closed_at"]) == bool(outcome)
    with tenant_session(user_a.tenant_id) as session:
        activities = session.scalars(
            select(Activity)
            .where(Activity.deal_id == deal["id"])
            .order_by(Activity.created_at)
        ).all()
        assert [a.body for a in activities] == [
            "new → bound",
            "bound → lost",
            "lost → quoted",
        ]
        assert all(
            a.type == "stage_change" and a.author_user_id == user_a.id
            for a in activities
        )
        assert (
            len(
                session.scalars(
                    select(AuditEntry).where(
                        AuditEntry.entity_id == deal["id"],
                        AuditEntry.action == "stage_change",
                    )
                ).all()
            )
            == 3
        )
    pipeline = client.get("/api/v1/pipeline", headers=headers).json()
    assert [g["stage"]["order"] for g in pipeline] == sorted(
        g["stage"]["order"] for g in pipeline
    )
    groups = {g["stage"]["key"]: g for g in pipeline}
    assert groups["new"]["total_cents"] == 300
    assert groups["quoted"]["total_cents"] == 1200
    assert groups["bound"]["deals"] == []
    # PATCH must not bypass transition invariants or history.
    response = client.patch(path, headers=headers, json={"stage_key": "bound"})
    assert response.status_code == 200 and response.json()["outcome"] == "won"


def test_invalid_stage_and_custom_are_atomic(client, user_a, auth):
    headers = auth(user_a)
    deal = create_deal(client, headers)
    path = f"{URL}/{deal['id']}"
    for method, target, body in [
        ("post", URL, {**deal, "stage_key": "interview"}),
        ("patch", path, {"stage_key": "interview"}),
        ("post", path + "/move", {"stage_key": "interview"}),
    ]:
        response = getattr(client, method)(target, headers=headers, json=body)
        assert response.status_code == 422
        assert "bound" in response.text and "new" in response.text
    for custom, field in [
        ({}, "renewal_date"),
        ({"unknown": 1}, "unknown"),
        ({"renewal_date": 42}, "renewal_date"),
    ]:
        response = client.patch(
            path, headers=headers, json={"title": "Bad", "custom": custom}
        )
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "custom", field]
    assert client.get(path, headers=headers).json() == deal


@pytest.mark.parametrize(
    "body",
    [
        {"title": ""},
        {"title": "x" * 201},
        {"amount_cents": -1},
        {"amount_cents": 1.2},
        {"currency": "usd"},
        {"currency": "USD\n"},
        {"title": None},
        {"contact_id": None},
        {"amount_cents": None},
        {"currency": None},
        {"stage_key": None},
        {"custom": None},
    ],
)
def test_invalid_bodies(client, user_a, auth, body):
    headers = auth(user_a)
    deal = create_deal(client, headers)
    assert client.post(URL, headers=headers, json={**deal, **body}).status_code == 422
    assert (
        client.patch(f"{URL}/{deal['id']}", headers=headers, json=body).status_code
        == 422
    )


def test_own_pack_and_terminal_creation(client, user_a, auth):
    with admin_session() as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(user_a.tenant_id)},
        )
        session.get(Tenant, user_a.tenant_id).pack_key = "job_search"
    deal = create_deal(
        client, auth(user_a), stage_key="offer", custom={"role": "Engineer"}
    )
    assert deal["outcome"] == "won" and deal["closed_at"]
    response = client.patch(
        f"{URL}/{deal['id']}",
        headers=auth(user_a),
        json={"custom": {"renewal_date": "2027-01-01"}},
    )
    assert response.status_code == 422
    keys = [
        g["stage"]["key"]
        for g in client.get("/api/v1/pipeline", headers=auth(user_a)).json()
    ]
    assert "offer" in keys and "bound" not in keys


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=101", "offset=-1", "contact_id=bad"]
)
def test_invalid_query(client, user_a, auth, query):
    assert client.get(f"{URL}?{query}", headers=auth(user_a)).status_code == 422


def test_search_is_literal_and_deleted_deals_leave_pipeline(client, user_a, auth):
    headers = auth(user_a)
    deal = create_deal(client, headers, title="100%_demo")
    create_deal(client, headers)
    page = client.get(URL, headers=headers, params={"q": "%_"}).json()
    assert page["items"] == [deal] and page["total"] == 1
    client.delete(f"{URL}/{deal['id']}", headers=headers)
    pipeline = client.get("/api/v1/pipeline", headers=headers).json()
    assert sum(g["total_cents"] for g in pipeline) == 1200
    assert all(d["id"] != deal["id"] for g in pipeline for d in g["deals"])


@pytest.mark.parametrize("entity", ["contact", "company"])
def test_deleted_references_404(client, user_a, auth, entity):
    headers = auth(user_a)
    contact = create_contact(client, headers)
    company = create_company(client, headers)
    key, value, target = (
        ("contact_id", contact["id"], f"/api/v1/contacts/{contact['id']}")
        if entity == "contact"
        else ("company_id", company, f"/api/v1/companies/{company}")
    )
    deal = create_deal(client, headers)
    assert client.delete(target, headers=headers).status_code == 204
    assert (
        client.post(URL, headers=headers, json={**deal, key: value}).status_code == 404
    )
    assert (
        client.patch(
            f"{URL}/{deal['id']}", headers=headers, json={key: value}
        ).status_code
        == 404
    )


def test_move_rolls_back_when_audit_fails(client, user_a, auth, monkeypatch):
    headers = auth(user_a)
    deal = create_deal(client, headers)

    def fail_record(*args, **kwargs):
        raise RuntimeError("Audit unavailable")

    monkeypatch.setattr("app.deals.service.record", fail_record)
    with pytest.raises(RuntimeError, match="Audit unavailable"):
        client.post(
            f"{URL}/{deal['id']}/move", headers=headers, json={"stage_key": "bound"}
        )
    assert client.get(f"{URL}/{deal['id']}", headers=headers).json() == deal
    with tenant_session(user_a.tenant_id) as session:
        assert (
            session.scalars(
                select(Activity).where(Activity.deal_id == deal["id"])
            ).all()
            == []
        )


def test_same_stage_move_keeps_close_time_and_records_write(client, user_a, auth):
    headers = auth(user_a)
    deal = create_deal(client, headers, stage_key="bound")
    response = client.post(
        f"{URL}/{deal['id']}/move", headers=headers, json={"stage_key": "bound"}
    )
    assert response.status_code == 200
    assert response.json()["closed_at"] == deal["closed_at"]
    with tenant_session(user_a.tenant_id) as session:
        assert (
            session.scalar(select(Activity).where(Activity.deal_id == deal["id"])).body
            == "bound → bound"
        )
        assert (
            session.scalar(
                select(AuditEntry).where(
                    AuditEntry.entity_id == deal["id"],
                    AuditEntry.action == "stage_change",
                )
            )
            is not None
        )


def test_permissions(client, user_a, viewer_a, auth):
    deal = create_deal(client, auth(user_a))
    path = f"{URL}/{deal['id']}"
    for target in (URL, path, "/api/v1/pipeline"):
        assert client.get(target).status_code == 401
        assert client.get(target, headers=auth(viewer_a)).status_code == 200
        assert (
            client.get(target, headers=auth(user_a, permissions=[])).status_code == 403
        )
    for method, target, body in [
        ("post", URL, deal),
        ("patch", path, {}),
        ("delete", path, None),
        ("post", path + "/move", {"stage_key": "bound"}),
    ]:
        kwargs = {"json": body} if body is not None else {}
        assert (
            getattr(client, method)(
                target, headers=auth(viewer_a), **kwargs
            ).status_code
            == 403
        )
