import json
import sys
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.deps import Principal, get_principal


def principal():
    return Principal("test|admin", uuid4(), uuid4(), "admin", frozenset({"audit:read"}))


def test_sanitize_unit():
    from app.audit.service import sanitize

    custom = {str(i): "€" * 1000 for i in range(6)}
    original = {
        "custom": custom,
        "body": "x" * 2001,
        "boundary": "x" * 2000,
        "nested": [{"api_key": "never-store", "name": "Demo"}],
        "Authorization": "Bearer never-store",
        "password": "never-store",
        "clientSecret": "never-store",
    }
    clean = sanitize(original)
    assert clean["custom"] == "<truncated>"
    assert clean["body"] == "<truncated>"
    assert clean["boundary"] == "x" * 2000
    assert "never-store" not in json.dumps(clean)
    assert clean["nested"][0]["name"] == "Demo"
    assert original["body"] == "x" * 2001
    assert sanitize({"custom": {"value": "ok"}}) == {"custom": {"value": "ok"}}


def test_context_unit():
    from app.audit.service import audit_principal, current_principal

    app = FastAPI()
    actor = principal()
    app.dependency_overrides[get_principal] = lambda: actor

    @app.get("/actor", dependencies=[Depends(audit_principal)])
    def actor_endpoint():
        return {"id": str(current_principal().user_id)}

    with TestClient(app) as client:
        assert client.get("/actor").json() == {"id": str(actor.user_id)}
    with pytest.raises(RuntimeError, match="principal"):
        current_principal()


def test_record_unit(monkeypatch):
    from app.audit.service import record

    monkeypatch.setitem(
        sys.modules, "app.audit.models", SimpleNamespace(AuditEntry=SimpleNamespace)
    )
    session = Mock()
    actor = principal()
    entity_id = uuid4()
    record(session, actor, "consent", "contact", entity_id, {"password": "never-store"})
    entry = session.add.call_args.args[0]
    assert entry.tenant_id == actor.tenant_id
    assert entry.actor_user_id == actor.user_id
    assert (entry.entity, entry.entity_id, entry.action) == (
        "contact",
        entity_id,
        "consent",
    )
    assert entry.diff == {"password": "<redacted>"}
    session.flush.assert_called_once_with()
    session.commit.assert_not_called()


@pytest.mark.parametrize("role", ["viewer", "agent"])
def test_permissions_unit(role):
    from app.audit.router import router
    from app.auth.roles import ROLE_PERMISSIONS

    app = FastAPI()
    actor = principal()
    app.dependency_overrides[get_principal] = lambda: Principal(
        actor.sub,
        actor.user_id,
        actor.tenant_id,
        role,
        ROLE_PERMISSIONS[role],
    )
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/api/v1/audit").status_code == 403


@pytest.mark.parametrize("entity", ["company", "contact"])
def test_service_writes_unit(entity, monkeypatch):
    from app.audit.service import _principal
    from app.companies import service as companies
    from app.companies.schemas import CompanyCreate, CompanyUpdate
    from app.contacts import service as contacts
    from app.contacts.schemas import ContactCreate, ContactUpdate

    actor = principal()
    if entity == "company":
        module, service, create, update = (
            companies,
            companies.CompanyService,
            CompanyCreate(name="Demo"),
            CompanyUpdate(name="Changed"),
        )
    else:
        module, service, create, update = (
            contacts,
            contacts.ContactService,
            ContactCreate(first_name="Demo", last_name="Person"),
            ContactUpdate(first_name="Changed"),
        )
    values = create.model_dump(mode="json")
    now = datetime.now(UTC)
    row = SimpleNamespace(id=uuid4(), created_at=now, updated_at=now, **values)
    repo = Mock(session=Mock(), tenant_id=actor.tenant_id)
    repo.session.get.return_value = SimpleNamespace(pack_key="insurance_fl")
    repo.create.return_value = row
    repo.get.return_value = row

    def change(*args):
        for key, value in update.model_dump(mode="json", exclude_unset=True).items():
            setattr(row, key, value)
        return row

    repo.update.side_effect = change
    repo.soft_delete.return_value = True
    recorder = Mock()
    monkeypatch.setattr(module, "record", recorder)
    token = _principal.set(actor)
    try:
        instance = service(repo)
        instance.create(create)
        instance.update(row.id, update)
        instance.soft_delete(row.id)
    finally:
        _principal.reset(token)
    assert [call.args[2] for call in recorder.call_args_list] == [
        "create",
        "update",
        "delete",
    ]
    for call in recorder.call_args_list:
        assert call.args[:2] == (repo.session, actor)
        assert call.args[3:5] == (entity, row.id)
    field = "name" if entity == "company" else "first_name"
    assert recorder.call_args_list[0].args[5] == values
    assert recorder.call_args_list[1].args[5] == {
        field: {"before": "Demo", "after": "Changed"}
    }
    assert list(recorder.call_args_list[2].args[5]) == ["deleted_at"]
    token = _principal.set(actor)
    try:
        instance.update(row.id, update)
        assert recorder.call_args.args[5] == {}
        recorder.reset_mock()
        repo.get.return_value = None
        repo.soft_delete.return_value = False
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as error:
            instance.update(uuid4(), update)
        assert error.value.status_code == 404
        with pytest.raises(HTTPException) as error:
            instance.soft_delete(uuid4())
        assert error.value.status_code == 404
        recorder.assert_not_called()
    finally:
        _principal.reset(token)


@pytest.mark.parametrize(
    "entity,payload,change",
    [
        ("companies", {"name": "Demo"}, {"name": "Changed"}),
        (
            "contacts",
            {"first_name": "Demo", "last_name": "Person"},
            {"first_name": "Changed"},
        ),
    ],
)
def test_crud_audit(client, user_a, auth, entity, payload, change):
    headers = auth(user_a)
    created = client.post(f"/api/v1/{entity}", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    entity_id = created.json()["id"]
    path = f"/api/v1/{entity}/{entity_id}"
    assert client.patch(path, headers=headers, json=change).status_code == 200
    assert client.delete(path, headers=headers).status_code == 204
    response = client.get(
        "/api/v1/audit", headers=headers, params={"entity_id": entity_id}
    )
    assert response.status_code == 200, response.text
    entries = response.json()["items"]
    assert [entry["action"] for entry in entries] == ["delete", "update", "create"]
    assert all(entry["actor_user_id"] == str(user_a.id) for entry in entries)
    assert all(
        entry["entity"] == ("company" if entity == "companies" else "contact")
        for entry in entries
    )
    field = next(iter(change))
    assert entries[1]["diff"] == {field: {"before": "Demo", "after": "Changed"}}
    assert list(entries[0]["diff"]) == ["deleted_at"]


def test_roles_and_tenant_filter(client, user_a, user_b, viewer_a, auth):
    for user in (user_b, viewer_a):
        assert client.get("/api/v1/audit", headers=auth(user)).status_code == 403
    for user in (user_a, user_b):
        assert (
            client.post(
                "/api/v1/companies", headers=auth(user), json={"name": "Demo"}
            ).status_code
            == 201
        )
    page = client.get("/api/v1/audit", headers=auth(user_a)).json()
    assert page["total"] == 1
    assert page["items"][0]["actor_user_id"] == str(user_a.id)
    assert (
        client.get(
            "/api/v1/audit", headers=auth(user_a), params={"entity": "contact"}
        ).json()["total"]
        == 0
    )
    assert (
        client.get(
            "/api/v1/audit", headers=auth(user_a), params={"limit": 1, "offset": 1}
        ).json()["items"]
        == []
    )
    assert (
        client.get(
            "/api/v1/audit", headers=auth(user_a), params={"limit": 101}
        ).status_code
        == 422
    )
    assert client.get("/api/v1/audit").status_code == 401


def test_record_transaction_and_truncation(tenant_a, user_a):
    from sqlalchemy import select

    from app.audit.models import AuditEntry
    from app.audit.service import record
    from app.db import tenant_session

    actor = Principal(user_a.auth0_sub, user_a.id, tenant_a, "admin", frozenset())
    entity_id = uuid4()
    with tenant_session(tenant_a) as session:
        record(
            session,
            actor,
            "update",
            "company",
            entity_id,
            {"custom": {str(i): "€" * 1000 for i in range(6)}, "token": "secret"},
        )
    with tenant_session(tenant_a) as session:
        entry = session.scalar(
            select(AuditEntry).where(AuditEntry.entity_id == entity_id)
        )
        assert entry.diff["custom"] == "<truncated>"
        assert "secret" not in json.dumps(entry.diff)
    with pytest.raises(RuntimeError), tenant_session(tenant_a) as session:
        record(session, actor, "delete", "company", UUID(int=1), {})
        raise RuntimeError("rollback")
    with tenant_session(tenant_a) as session:
        assert (
            session.scalar(
                select(AuditEntry).where(AuditEntry.entity_id == UUID(int=1))
            )
            is None
        )


def test_record_system_has_null_actor_and_sanitizes(tenant_a):
    from sqlalchemy import select

    from app.audit.models import AuditEntry
    from app.audit.service import record_system
    from app.db import tenant_session

    entity_id = uuid4()
    with tenant_session(tenant_a) as session:
        record_system(session, tenant_a, "resolve", "reminder", entity_id,
                      {"nested": {"api_key": "never-store"}, "status": "resolved"})
    with tenant_session(tenant_a) as session:
        entry = session.scalar(select(AuditEntry).where(AuditEntry.entity_id == entity_id))
        assert entry.actor_user_id is None
        assert entry.action == "resolve"
        assert entry.diff == {"nested": {"api_key": "<redacted>"}, "status": "resolved"}
