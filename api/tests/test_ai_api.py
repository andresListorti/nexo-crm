import json
from uuid import UUID

import pytest
from sqlalchemy import select

from app.ai.deps import get_ai_provider
from app.ai.models import AISuggestion
from app.ai.providers import AIError
from app.audit.models import AuditEntry
from app.db import tenant_session


@pytest.fixture
def target(client, user_a, auth):
    headers = auth(user_a)
    response = client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "first_name": "Ana",
            "last_name": "Demo",
            "preferred_language": "es",
        },
    )
    assert response.status_code == 201
    return headers, response.json()["id"]


def consent(client, headers, cid, status="granted"):
    response = client.post(
        f"/api/v1/contacts/{cid}/consents",
        headers=headers,
        json={"channel": "email", "status": status, "source": "Demo"},
    )
    assert response.status_code == 201


def generate(client, headers, cid, kind="summary", **values):
    return client.post(
        f"/api/v1/contacts/{cid}/ai/{kind}",
        headers=headers,
        json={"channel": "email", **values} if kind == "followup" else None,
    )


@pytest.mark.parametrize("kind", ["summary", "score", "followup"])
def test_empty_contact_generates_proposed_fake_and_audit(client, user_a, target, kind):
    headers, cid = target
    if kind == "followup":
        consent(client, headers, cid)
    response = generate(client, headers, cid, kind)
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["status"] == "proposed"
    assert row["kind"] == kind
    assert row["provider"] == "fake"
    assert row["activity_id"] is None
    assert (
        client.get(f"/api/v1/contacts/{cid}/timeline", headers=headers).json()["total"]
        == 0
    )
    with tenant_session(user_a.tenant_id) as session:
        entry = session.scalar(
            select(AuditEntry).where(AuditEntry.entity == "ai_suggestion")
        )
        assert entry.entity_id == UUID(row["id"])
        assert set(entry.diff) == {
            "kind",
            "provider",
            "model",
            "prompt_version",
            "status",
        }
        assert "output" not in json.dumps(entry.diff)


def test_followup_consent_and_languages(client, user_a, target):
    headers, cid = target
    response = generate(client, headers, cid, "followup")
    assert response.status_code == 409
    assert response.json()["detail"] == "No granted consent for channel email"
    with tenant_session(user_a.tenant_id) as session:
        assert session.scalar(select(AISuggestion)) is None
    consent(client, headers, cid)
    for language, expected in [(None, "es"), ("en", "en")]:
        response = generate(client, headers, cid, "followup", language=language)
        assert response.status_code == 201
        assert response.json()["output"]["language"] == expected
        assert response.json()["language"] == expected


def test_daily_cap_is_per_tenant(
    client, user_b, auth, auth_settings, target, monkeypatch
):
    headers, cid = target
    monkeypatch.setattr(auth_settings, "ai_max_calls_per_day", 2)
    assert generate(client, headers, cid).status_code == 201
    assert generate(client, headers, cid, "score").status_code == 201
    response = generate(client, headers, cid)
    assert response.status_code == 429
    assert response.json()["detail"] == "AI daily limit reached"
    other = client.post(
        "/api/v1/contacts",
        headers=auth(user_b),
        json={
            "first_name": "Other",
            "last_name": "Demo",
        },
    ).json()["id"]
    assert generate(client, auth(user_b), other).status_code == 201


@pytest.mark.parametrize("kind", ["summary", "score", "followup"])
def test_provider_error_is_sanitized_and_does_not_persist(client, user_a, target, kind):
    class Broken:
        name = "broken"
        model = "demo"

        def fail(self, *args):
            raise AIError("secret-key-must-not-leak")

        summarize = score_lead = draft_followup = fail

    headers, cid = target
    if kind == "followup":
        consent(client, headers, cid)
    client.app.dependency_overrides[get_ai_provider] = lambda: Broken()
    response = generate(client, headers, cid, kind)
    assert response.status_code == 502
    assert response.json() == {"detail": "AI provider unavailable"}
    with tenant_session(user_a.tenant_id) as session:
        assert session.scalar(select(AISuggestion)) is None
        assert (
            session.scalar(
                select(AuditEntry).where(AuditEntry.entity == "ai_suggestion")
            )
            is None
        )


@pytest.mark.parametrize("kind", ["summary", "score", "followup"])
@pytest.mark.parametrize("edited", [None, "  Verbatim edited note\n"])
def test_accept_creates_one_note_and_audits(client, user_a, target, kind, edited):
    headers, cid = target
    if kind == "followup":
        consent(client, headers, cid)
    row = generate(client, headers, cid, kind).json()
    path = f"/api/v1/ai/suggestions/{row['id']}"
    response = client.post(
        path + "/accept", headers=headers, json={"edited_text": edited}
    )
    assert response.status_code == 200, response.text
    accepted = response.json()
    assert accepted["status"] == "accepted"
    assert accepted["decided_at"]
    notes = client.get(f"/api/v1/contacts/{cid}/timeline", headers=headers).json()[
        "items"
    ]
    assert len(notes) == 1
    assert notes[0]["id"] == accepted["activity_id"]
    assert notes[0]["type"] == "note"
    output = row["output"]
    expected = (
        output["summary"] + "".join("\n- " + x for x in output["key_points"])
        if kind == "summary"
        else "\n\n".join(x for x in [output["subject"], output["body"]] if x)
        if kind == "followup"
        else f"Score {output['score']}/100"
        + "".join("\n- " + x for x in output["reasons"])
    )
    assert notes[0]["body"] == (edited if edited is not None else expected)
    for action in ["accept", "reject"]:
        assert (
            client.post(path + "/" + action, headers=headers, json={}).status_code
            == 409
        )
    with tenant_session(user_a.tenant_id) as session:
        stored = session.get(AISuggestion, UUID(row["id"]))
        assert stored.decided_by == user_a.id
        entries = session.scalars(
            select(AuditEntry).where(AuditEntry.entity == "ai_suggestion")
        ).all()
        assert {e.action for e in entries} == {"create", "ai_accept"}
        assert all(
            set(e.diff) == {"kind", "provider", "model", "prompt_version", "status"}
            for e in entries
        )


def test_reject_and_list_filter(client, target):
    headers, cid = target
    first = generate(client, headers, cid).json()
    second = generate(client, headers, cid, "score").json()
    path = f"/api/v1/ai/suggestions/{first['id']}"
    response = client.post(path + "/reject", headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["activity_id"] is None
    for action in ["accept", "reject"]:
        assert (
            client.post(path + "/" + action, headers=headers, json={}).status_code
            == 409
        )
    base = f"/api/v1/contacts/{cid}/ai/suggestions"
    rows = client.get(base, headers=headers).json()
    assert [r["id"] for r in rows] == [second["id"], first["id"]]
    assert client.get(base + "?status=proposed", headers=headers).json() == [second]
    assert client.get(base + "?status=accepted", headers=headers).json() == []
    assert client.get(base + "?status=invalid", headers=headers).status_code == 422


def test_revoked_consent_blocks_accept(client, target):
    headers, cid = target
    consent(client, headers, cid)
    row = generate(client, headers, cid, "followup").json()
    consent(client, headers, cid, "revoked")
    response = client.post(
        f"/api/v1/ai/suggestions/{row['id']}/accept", headers=headers, json={}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "No granted consent for channel email"
    assert (
        client.get(f"/api/v1/contacts/{cid}/timeline", headers=headers).json()["total"]
        == 0
    )


@pytest.mark.parametrize("unavailable", ["tenant", "deleted"])
def test_unavailable_contact_and_suggestion_404(
    client, user_b, auth, target, unavailable
):
    headers, cid = target
    row = generate(client, headers, cid).json()
    if unavailable == "tenant":
        headers = auth(user_b)
    else:
        assert (
            client.delete(f"/api/v1/contacts/{cid}", headers=headers).status_code == 204
        )
    for kind in ["summary", "score", "followup"]:
        assert generate(client, headers, cid, kind).status_code == 404
    assert (
        client.get(
            f"/api/v1/contacts/{cid}/ai/suggestions", headers=headers
        ).status_code
        == 404
    )
    for action in ["accept", "reject"]:
        assert (
            client.post(
                f"/api/v1/ai/suggestions/{row['id']}/{action}", headers=headers, json={}
            ).status_code
            == 404
        )


def test_permissions_and_validation(client, user_a, viewer_a, auth, target):
    headers, cid = target
    row = generate(client, headers, cid).json()
    paths = [
        ("post", f"/api/v1/contacts/{cid}/ai/{kind}", {"channel": "email"})
        for kind in ["summary", "score", "followup"]
    ]
    paths += [("get", f"/api/v1/contacts/{cid}/ai/suggestions", None)]
    paths += [
        ("post", f"/api/v1/ai/suggestions/{row['id']}/{action}", {})
        for action in ["accept", "reject"]
    ]
    for method, path, body in paths:
        kwargs = {"json": body} if method == "post" else {}
        assert getattr(client, method)(path, **kwargs).status_code == 401
        assert (
            getattr(client, method)(path, headers=auth(viewer_a), **kwargs).status_code
            == 403
        )
        if "/suggestions/" in path:
            assert (
                getattr(client, method)(
                    path, headers=auth(user_a, permissions=["ai:use"]), **kwargs
                ).status_code
                == 403
            )
    assert (
        client.post(
            f"/api/v1/ai/suggestions/{row['id']}/accept",
            headers=headers,
            json={"edited_text": "x" * 4001},
        ).status_code
        == 422
    )


@pytest.mark.parametrize("action", ["generate", "accept", "reject"])
def test_audit_failure_rolls_back_workflow(client, user_a, target, monkeypatch, action):
    from app.activities.models import Activity
    from app.ai import service

    headers, cid = target
    row = generate(client, headers, cid).json() if action != "generate" else None

    def fail(*args, **kwargs):
        raise RuntimeError("Audit unavailable")

    monkeypatch.setattr(service, "record", fail)
    with pytest.raises(RuntimeError, match="Audit unavailable"):
        if action == "generate":
            generate(client, headers, cid)
        else:
            client.post(
                f"/api/v1/ai/suggestions/{row['id']}/{action}", headers=headers, json={}
            )
    with tenant_session(user_a.tenant_id) as session:
        assert session.scalar(select(Activity)) is None
        rows = session.scalars(select(AISuggestion)).all()
        if row is None:
            assert rows == []
        else:
            assert len(rows) == 1
            assert rows[0].status == "proposed"
            assert rows[0].decided_by is None
            assert rows[0].activity_id is None
