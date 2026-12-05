from uuid import UUID

from app.ai.context import build_contact_context
from app.db import tenant_session
from tests.test_activities import activity, contact, deal


def test_context_excludes_ids_email_phone_consents(client, user_a, auth):
    headers = auth(user_a)
    company = client.post(
        "/api/v1/companies", headers=headers, json={"name": "Example"}
    ).json()
    response = client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "first_name": "Ana",
            "last_name": "Demo",
            "company_id": company["id"],
            "email": "private@example.com",
            "phone": "+15551234567",
        },
    )
    assert response.status_code == 201, response.text
    row = response.json()
    did = deal(client, headers, row["id"])
    assert (
        client.post(
            f"/api/v1/contacts/{row['id']}/consents",
            headers=headers,
            json={
                "channel": "email",
                "status": "granted",
                "source": "Private consent source",
            },
        ).status_code
        == 201
    )
    with tenant_session(user_a.tenant_id) as session:
        ctx = build_contact_context(session, user_a.tenant_id, UUID(row["id"]), "en")
    encoded = ctx.model_dump_json()
    for value in [
        row["id"],
        company["id"],
        did,
        str(user_a.tenant_id),
        row["email"],
        row["phone"],
    ]:
        assert value not in encoded
    assert "consent" not in encoded
    assert "Private consent source" not in encoded
    assert ctx.company_name == "Example"
    assert ctx.deals[0].title == "Demo"


def test_context_limits_activities_to_20_newest(client, user_a, auth):
    headers = auth(user_a)
    cid = contact(client, headers)
    did = deal(client, headers, cid)
    for i in range(23):
        activity(client, headers, deal_id=did, body=f"Note {i}")
    with tenant_session(user_a.tenant_id) as session:
        ctx = build_contact_context(session, user_a.tenant_id, UUID(cid), "en")
    assert [a.body for a in ctx.recent_activities] == [
        f"Note {i}" for i in range(22, 2, -1)
    ]


def test_context_stage_labels_follow_locale(client, user_a, auth):
    headers = auth(user_a)
    cid = contact(client, headers)
    deal(client, headers, cid)
    with tenant_session(user_a.tenant_id) as session:
        en = build_contact_context(session, user_a.tenant_id, UUID(cid), "en")
        es = build_contact_context(session, user_a.tenant_id, UUID(cid), "es")
    assert en.deals[0].stage_label == "New"
    assert es.deals[0].stage_label == "Nuevo"
