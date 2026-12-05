from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.audit.models import AuditEntry
from app.consent.models import Consent
from app.db import tenant_session


def contact_path(client, headers):
    response = client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Consent", "last_name": "Demo"},
    )
    assert response.status_code == 201, response.text
    return f"/api/v1/contacts/{response.json()['id']}/consents"


def append(client, path, headers, channel="call", status="granted"):
    response = client.post(
        path,
        headers=headers,
        json={"channel": channel, "status": status, "source": "Demo form"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_append_history_current_and_audit(client, user_a, auth):
    headers = auth(user_a)
    path = contact_path(client, headers)
    assert client.get(path, headers=headers).json() == {
        "current": {"call": "none", "sms": "none", "email": "none"},
        "history": [],
    }
    start = datetime.now(UTC)
    rows = [
        append(client, path, headers, "call", "revoked"),
        append(client, path, headers, "email"),
        append(client, path, headers, "call"),
        append(client, path, headers, "call"),
        append(client, path, headers, "sms"),
        append(client, path, headers, "email", "revoked"),
    ]
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "current": {"call": "granted", "sms": "granted", "email": "revoked"},
        "history": list(reversed(rows)),
    }
    assert len({row["id"] for row in rows}) == len(rows)
    for row in rows:
        assert row["captured_by"] == str(user_a.id)
        assert row["contact_id"] == path.split("/")[-2]
        assert row["source"] == "Demo form"
        assert start <= datetime.fromisoformat(row["captured_at"]) <= datetime.now(UTC)
    with tenant_session(user_a.tenant_id) as session:
        entries = session.scalars(
            select(AuditEntry).where(
                AuditEntry.action == "consent",
            )
        ).all()
        assert len(entries) == len(rows)
        assert {str(entry.entity_id) for entry in entries} == {r["id"] for r in rows}
        for entry in entries:
            assert entry.entity == "consent"
            assert entry.actor_user_id == user_a.id
            row = next(row for row in rows if row["id"] == str(entry.entity_id))
            assert entry.diff["channel"] == row["channel"]
            assert entry.diff["status"] == row["status"]
            assert entry.diff["contact_id"] == row["contact_id"]


@pytest.mark.parametrize("kind", ["other_tenant", "deleted", "missing"])
def test_unavailable_contact_404(client, user_a, user_b, auth, kind):
    headers = auth(user_a)
    path = contact_path(client, auth(user_b) if kind == "other_tenant" else headers)
    if kind == "deleted":
        append(client, path, headers)
        assert (
            client.delete(path.removesuffix("/consents"), headers=headers).status_code
            == 204
        )
    elif kind == "missing":
        path = f"/api/v1/contacts/{uuid4()}/consents"
    for method in ["get", "post"]:
        kwargs = (
            {"json": {"channel": "call", "status": "granted", "source": "Demo"}}
            if method == "post"
            else {}
        )
        response = getattr(client, method)(path, headers=headers, **kwargs)
        assert response.status_code == 404
        assert response.json() == {"detail": "Contact not found"}


def test_permissions(client, user_a, viewer_a, auth):
    path = contact_path(client, auth(user_a))
    body = {"channel": "call", "status": "granted", "source": "Demo"}
    for method in ["get", "post"]:
        kwargs = {"json": body} if method == "post" else {}
        assert getattr(client, method)(path, **kwargs).status_code == 401
        assert (
            getattr(client, method)(
                path, headers=auth(user_a, permissions=[]), **kwargs
            ).status_code
            == 403
        )
    assert client.get(path, headers=auth(viewer_a)).status_code == 200
    assert client.post(path, headers=auth(viewer_a), json=body).status_code == 403


@pytest.mark.parametrize(
    "override",
    [
        {"channel": "fax"},
        {"status": "none"},
        {"source": ""},
        {"source": "x" * 101},
        {"source": None},
    ],
)
def test_invalid_input(client, user_a, auth, override):
    headers = auth(user_a)
    path = contact_path(client, headers)
    response = client.post(
        path,
        headers=headers,
        json={
            "channel": "call",
            "status": "granted",
            "source": "Demo",
            **override,
        },
    )
    assert response.status_code == 422
    assert client.get(path, headers=headers).json()["history"] == []


def test_current_consent_uses_capture_time_and_explicit_tenant(
    client, user_a, user_b, auth
):
    from app.consent.service import current_consent

    path = contact_path(client, auth(user_a))
    contact_id = UUID(path.split("/")[-2])
    with tenant_session(user_a.tenant_id) as session:
        for status, age in [("granted", 0), ("revoked", 1)]:
            session.add(
                Consent(
                    tenant_id=user_a.tenant_id,
                    contact_id=contact_id,
                    channel="call",
                    status=status,
                    source="Demo",
                    captured_by=user_a.id,
                    captured_at=datetime.now(UTC) - timedelta(days=age),
                )
            )
        session.flush()
        assert (
            current_consent(session, user_a.tenant_id, contact_id, "call") == "granted"
        )
        assert current_consent(session, user_a.tenant_id, contact_id, "email") == "none"
        assert current_consent(session, user_b.tenant_id, contact_id, "call") == "none"
    assert client.get(path, headers=auth(user_a)).json()["current"]["call"] == "granted"


def test_audit_failure_rolls_back_consent(client, user_a, auth, monkeypatch):
    from app.consent import service

    headers = auth(user_a)
    path = contact_path(client, headers)

    def fail(*args, **kwargs):
        raise RuntimeError("Audit unavailable")

    monkeypatch.setattr(service, "record", fail)
    with pytest.raises(RuntimeError, match="Audit unavailable"):
        client.post(
            path,
            headers=headers,
            json={
                "channel": "call",
                "status": "granted",
                "source": "Demo",
            },
        )
    assert client.get(path, headers=headers).json()["history"] == []
