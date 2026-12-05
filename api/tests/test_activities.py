from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.activities.models import Activity
from app.audit.models import AuditEntry
from app.db import tenant_session


def contact(client, headers):
    response = client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Activity", "last_name": "Demo"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def deal(client, headers, contact_id):
    response = client.post(
        "/api/v1/deals",
        headers=headers,
        json={
            "contact_id": contact_id,
            "title": "Demo",
            "amount_cents": 0,
            "stage_key": "new",
            "custom": {"renewal_date": "2027-01-01"},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def activity(client, headers, **values):
    response = client.post(
        "/api/v1/activities",
        headers=headers,
        json={"type": "note", "body": "Demo note", **values},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("channel", ["call", "email"])
@pytest.mark.parametrize("deal_only", [False, True])
def test_consent_warning_is_advisory_and_uses_current_consent(
    client,
    user_a,
    auth,
    channel,
    deal_only,
):
    headers = auth(user_a)
    cid = contact(client, headers)
    target = (
        {"deal_id": deal(client, headers, cid)} if deal_only else {"contact_id": cid}
    )
    for status, warning in [(None, True), ("granted", False), ("revoked", True)]:
        if status:
            assert (
                client.post(
                    f"/api/v1/contacts/{cid}/consents",
                    headers=headers,
                    json={"channel": channel, "status": status, "source": "Demo"},
                ).status_code
                == 201
            )
        row = activity(
            client,
            headers,
            type=channel,
            done_at=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
            **target,
        )
        assert row["consent_warning"] is warning
        assert row["author_user_id"] == str(user_a.id)


def test_timeline_includes_deals_newest_first_and_paginates(client, user_a, auth):
    headers = auth(user_a)
    cid = contact(client, headers)
    did = deal(client, headers, cid)
    first = activity(client, headers, contact_id=cid)
    second = activity(client, headers, deal_id=did)
    third = activity(client, headers, contact_id=cid, deal_id=did)
    activity(client, headers, contact_id=contact(client, headers))
    path = f"/api/v1/contacts/{cid}/timeline"
    result = client.get(path, headers=headers).json()
    assert result["items"] == [third, second, first]
    assert result["total"] == 3
    assert client.get(path + "?limit=1&offset=1", headers=headers).json() == {
        "items": [second],
        "total": 3,
        "limit": 1,
        "offset": 1,
    }
    for query in ["limit=0", "limit=101", "offset=-1"]:
        assert client.get(path + "?" + query, headers=headers).status_code == 422


def test_stage_changes_from_deals_are_immutable(client, user_a, auth):
    headers = auth(user_a)
    cid = contact(client, headers)
    did = deal(client, headers, cid)
    assert (
        client.post(
            f"/api/v1/deals/{did}/move",
            headers=headers,
            json={"stage_key": "contacted"},
        ).status_code
        == 200
    )
    rows = client.get(f"/api/v1/contacts/{cid}/timeline", headers=headers).json()[
        "items"
    ]
    assert len(rows) == 1
    assert rows[0]["type"] == "stage_change"
    assert (
        client.patch(
            f"/api/v1/activities/{rows[0]['id']}",
            headers=headers,
            json={"body": "edited"},
        ).status_code
        == 409
    )
    assert (
        client.get(
            f"/api/v1/contacts/{cid}/timeline",
            headers=headers,
        ).json()["items"]
        == rows
    )


def test_tasks_filters_patch_and_audit(client, user_a, user_b, auth):
    headers = auth(user_a)
    cid = contact(client, headers)
    now = datetime.now(UTC)
    early = activity(
        client,
        headers,
        type="task",
        contact_id=cid,
        due_at=(now - timedelta(days=1)).isoformat(),
    )
    late = activity(
        client,
        headers,
        type="task",
        contact_id=cid,
        due_at=(now + timedelta(days=1)).isoformat(),
    )
    undated = activity(client, headers, type="task", contact_id=cid)
    activity(client, headers, contact_id=cid)
    other_headers = auth(user_b)
    activity(
        client, other_headers, type="task", contact_id=contact(client, other_headers)
    )
    assert {r["id"] for r in client.get("/api/v1/tasks", headers=headers).json()} == {
        early["id"],
        late["id"],
        undated["id"],
    }
    assert client.get(
        "/api/v1/tasks",
        headers=headers,
        params={"due_before": now.isoformat()},
    ).json() == [early]
    response = client.patch(
        f"/api/v1/activities/{early['id']}",
        headers=headers,
        json={"body": "Completed", "done_at": now.isoformat()},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["done_at"] == now.isoformat().replace("+00:00", "Z")
    assert updated["body"] == "Completed"
    assert {r["id"] for r in client.get("/api/v1/tasks", headers=headers).json()} == {
        late["id"],
        undated["id"],
    }
    assert client.get("/api/v1/tasks?done=true", headers=headers).json() == [updated]
    with tenant_session(user_a.tenant_id) as session:
        entries = session.scalars(
            select(AuditEntry)
            .where(
                AuditEntry.entity == "activity",
                AuditEntry.entity_id == UUID(early["id"]),
            )
            .order_by(AuditEntry.created_at)
        ).all()
        assert [entry.action for entry in entries] == ["create", "update"]
        assert all(entry.actor_user_id == user_a.id for entry in entries)
        assert entries[0].diff["type"] == "task"
        assert entries[1].diff == {
            "body": {"before": "Demo note", "after": "Completed"},
            "done_at": {"before": None, "after": updated["done_at"]},
        }
    assert (
        client.patch(
            f"/api/v1/activities/{early['id']}",
            headers=headers,
            json={"done_at": None},
        ).status_code
        == 200
    )


@pytest.mark.parametrize("kind", ["other_tenant", "deleted", "missing"])
@pytest.mark.parametrize("target", ["contact", "deal"])
def test_unavailable_targets_and_activities_404(
    client, user_a, user_b, auth, kind, target
):
    headers = auth(user_a)
    owner = auth(user_b) if kind == "other_tenant" else headers
    cid = contact(client, owner)
    tid = deal(client, owner, cid) if target == "deal" else cid
    row = activity(client, owner, **{f"{target}_id": tid})
    if kind == "deleted":
        assert (
            client.delete(f"/api/v1/{target}s/{tid}", headers=owner).status_code == 204
        )
    elif kind == "missing":
        tid, row["id"] = str(uuid4()), str(uuid4())
    assert (
        client.post(
            "/api/v1/activities",
            headers=headers,
            json={"type": "note", "body": "Demo", f"{target}_id": tid},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/activities/{row['id']}",
            headers=headers,
            json={"body": "edited"},
        ).status_code
        == 404
    )
    if target == "contact":
        assert (
            client.get(f"/api/v1/contacts/{tid}/timeline", headers=headers).status_code
            == 404
        )
    assert client.get("/api/v1/tasks", headers=headers).json() == []


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"type": "stage_change"},
        {"body": "x" * 10001},
        {"body": None},
        {"due_at": "tomorrow"},
        {"tenant_id": str(uuid4())},
    ],
)
def test_invalid_create(client, user_a, auth, values):
    headers = auth(user_a)
    cid = contact(client, headers)
    body = {"type": "note", "body": "Demo", "contact_id": cid, **values}
    if not values:
        body.pop("contact_id")
    assert (
        client.post("/api/v1/activities", headers=headers, json=body).status_code == 422
    )
    assert (
        client.get(f"/api/v1/contacts/{cid}/timeline", headers=headers).json()["total"]
        == 0
    )


def test_permissions_and_patch_validation(client, user_a, viewer_a, auth):
    headers = auth(user_a)
    cid = contact(client, headers)
    row = activity(client, headers, contact_id=cid)
    for method, path, body in [
        (
            "post",
            "/api/v1/activities",
            {"contact_id": cid, "type": "note", "body": "Demo"},
        ),
        ("patch", f"/api/v1/activities/{row['id']}", {"body": "edited"}),
        ("get", f"/api/v1/contacts/{cid}/timeline", None),
        ("get", "/api/v1/tasks", None),
    ]:
        kwargs = {"json": body} if body else {}
        assert getattr(client, method)(path, **kwargs).status_code == 401
        assert (
            getattr(client, method)(
                path,
                headers=auth(user_a, permissions=[]),
                **kwargs,
            ).status_code
            == 403
        )
        assert getattr(client, method)(
            path, headers=auth(viewer_a), **kwargs
        ).status_code == (200 if method == "get" else 403)
    for body in [
        {"body": None},
        {"body": "x" * 10001},
        {"type": "stage_change"},
        {"contact_id": str(uuid4())},
        {"consent_warning": False},
    ]:
        assert (
            client.patch(
                f"/api/v1/activities/{row['id']}",
                headers=headers,
                json=body,
            ).status_code
            == 422
        )


def test_audit_failure_rolls_back_create_and_update(client, user_a, auth, monkeypatch):
    from app.activities import service

    headers = auth(user_a)
    cid = contact(client, headers)
    row = activity(client, headers, contact_id=cid)

    def fail(*args, **kwargs):
        raise RuntimeError("Audit unavailable")

    monkeypatch.setattr(service, "record", fail)
    for method, path, body in [
        (
            "post",
            "/api/v1/activities",
            {"contact_id": cid, "type": "task", "body": "Demo"},
        ),
        ("patch", f"/api/v1/activities/{row['id']}", {"body": "edited"}),
    ]:
        with pytest.raises(RuntimeError, match="Audit unavailable"):
            getattr(client, method)(path, headers=headers, json=body)
    with tenant_session(user_a.tenant_id) as session:
        rows = session.scalars(select(Activity)).all()
        assert len(rows) == 1
        assert rows[0].body == "Demo note"


def test_both_targets_validate_contact_before_relationship(
    client, user_a, user_b, auth
):
    headers = auth(user_a)
    cid = contact(client, headers)
    did = deal(client, headers, cid)
    foreign = contact(client, auth(user_b))
    unrelated = contact(client, headers)
    for target, status in [(foreign, 404), (unrelated, 422)]:
        assert (
            client.post(
                "/api/v1/activities",
                headers=headers,
                json={
                    "type": "call",
                    "body": "Demo",
                    "contact_id": target,
                    "deal_id": did,
                },
            ).status_code
            == status
        )


@pytest.mark.parametrize("deleted_target", ["contact", "deal"])
def test_deleted_targets_hide_tasks_and_deal_only_activities(
    client,
    user_a,
    auth,
    deleted_target,
):
    headers = auth(user_a)
    cid = contact(client, headers)
    did = deal(client, headers, cid)
    row = activity(client, headers, type="task", deal_id=did)
    target_id = cid if deleted_target == "contact" else did
    assert (
        client.delete(
            f"/api/v1/{deleted_target}s/{target_id}",
            headers=headers,
        ).status_code
        == 204
    )
    assert client.get("/api/v1/tasks", headers=headers).json() == []
    assert (
        client.patch(
            f"/api/v1/activities/{row['id']}",
            headers=headers,
            json={"body": "edited"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/activities",
            headers=headers,
            json={"type": "task", "body": "Demo", "deal_id": did},
        ).status_code
        == 404
    )
    response = client.get(f"/api/v1/contacts/{cid}/timeline", headers=headers)
    if deleted_target == "contact":
        assert response.status_code == 404
    else:
        assert response.json()["items"] == []
