import json
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.companies.models import Company
from app.contacts.models import Contact
from app.db import tenant_session

URL = "/api/v1/contacts"


def create_contact(client, headers, **values):
    response = client.post(
        URL, headers=headers, json={"first_name": "Ana", "last_name": "Demo", **values}
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_company(client, headers):
    response = client.post("/api/v1/companies", headers=headers, json={"name": "Demo"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_create_get_update_and_unlink(client, user_a, auth):
    headers = auth(user_a)
    company_id = create_company(client, headers)
    contact = create_contact(
        client,
        headers,
        company_id=company_id,
        email="ana@example.com",
        phone="+54 (11) 1234-5678",
        preferred_language="es",
        custom={"county": "Miami-Dade"},
    )
    assert set(contact) == {
        "id",
        "company_id",
        "first_name",
        "last_name",
        "email",
        "phone",
        "preferred_language",
        "custom",
        "created_at",
        "updated_at",
    }
    assert contact["company_id"] == company_id
    assert contact["email"] == "ana@example.com"
    assert contact["phone"] == "+54 (11) 1234-5678"
    assert contact["preferred_language"] == "es"
    assert contact["custom"] == {"county": "Miami-Dade"}
    path = f"{URL}/{contact['id']}"
    response = client.get(path, headers=headers)
    assert response.status_code == 200 and response.json() == contact
    response = client.patch(path, headers=headers, json={"first_name": "Ann"})
    assert response.status_code == 200
    updated = response.json()
    assert updated["first_name"] == "Ann" and updated["last_name"] == "Demo"
    assert updated["company_id"] == company_id
    assert updated["created_at"] == contact["created_at"]
    assert updated["updated_at"] >= contact["updated_at"]
    replacement_id = create_company(client, headers)
    response = client.patch(path, headers=headers, json={"company_id": replacement_id})
    assert response.status_code == 200
    assert response.json()["company_id"] == replacement_id
    response = client.patch(
        path, headers=headers, json={"company_id": None, "email": None, "phone": None}
    )
    assert response.status_code == 200
    assert all(
        response.json()[field] is None for field in ["company_id", "email", "phone"]
    )
    assert client.patch(path, headers=headers, json={}).json() == response.json()


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
@pytest.mark.parametrize("missing", [False, True])
def test_other_tenant_or_missing_contact_404(
    client, user_a, user_b, auth, method, missing
):
    contact = create_contact(client, auth(user_a))
    contact_id = str(uuid4()) if missing else contact["id"]
    kwargs = {"json": {"first_name": "Intrusion"}} if method == "patch" else {}
    response = getattr(client, method)(
        f"{URL}/{contact_id}", headers=auth(user_b), **kwargs
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Contact not found"}
    assert client.get(f"{URL}/{contact['id']}", headers=auth(user_a)).json() == contact


@pytest.mark.parametrize("company_kind", ["other_tenant", "deleted", "missing"])
def test_unavailable_company_rejected_on_create_and_patch(
    client, user_a, user_b, auth, company_kind
):
    headers = auth(user_a)
    company_id = create_company(
        client, auth(user_b) if company_kind == "other_tenant" else headers
    )
    if company_kind == "deleted":
        assert (
            client.delete(
                f"/api/v1/companies/{company_id}", headers=headers
            ).status_code
            == 204
        )
    elif company_kind == "missing":
        company_id = str(uuid4())
    contact = create_contact(client, headers)
    for method, path, body in [
        ("post", URL, {"first_name": "Ana", "last_name": "Demo"}),
        ("patch", f"{URL}/{contact['id']}", {"first_name": "Changed"}),
    ]:
        response = getattr(client, method)(
            path, headers=headers, json={**body, "company_id": company_id}
        )
        assert response.status_code == 404
        assert response.json() == {"detail": "Company not found"}
    assert client.get(f"{URL}/{contact['id']}", headers=headers).json() == contact
    assert client.get(URL, headers=headers).json()["total"] == 1


def test_list_search_filter_and_pagination(client, user_a, user_b, auth):
    headers = auth(user_a)
    company_id = create_company(client, headers)
    first = create_contact(client, headers, first_name="Ada", company_id=company_id)
    create_contact(client, headers, first_name="Ben", last_name="Alpha")
    create_contact(client, headers, first_name="Zoe", email="alpha@example.com")
    create_contact(client, auth(user_b), first_name="Hidden", last_name="Alpha")
    page = client.get(URL, headers=headers).json()
    assert page["total"] == 3 and page["limit"] == 25 and page["offset"] == 0
    assert [item["first_name"] for item in page["items"]] == ["Ben", "Ada", "Zoe"]
    for query, expected in [("aDa", "Ada"), ("ALPHA", "Ben")]:
        page = client.get(URL, headers=headers, params={"q": query}).json()
        assert expected in [item["first_name"] for item in page["items"]]
        assert page["total"] == (2 if query == "ALPHA" else 1)
    page = client.get(URL, headers=headers, params={"q": "alpha@"}).json()
    assert [item["first_name"] for item in page["items"]] == ["Zoe"]
    page = client.get(URL, headers=headers, params={"limit": 1, "offset": 1}).json()
    assert len(page["items"]) == 1 and page["total"] == 3
    assert page["items"] == [first]
    page = client.get(URL, headers=headers, params={"company_id": company_id}).json()
    assert page["items"] == [first] and page["total"] == 1
    assert (
        client.get(URL, headers=headers, params={"company_id": str(uuid4())}).json()[
            "total"
        ]
        == 0
    )
    assert (
        client.get(
            URL, headers=headers, params={"company_id": company_id, "q": "missing"}
        ).json()["total"]
        == 0
    )
    assert client.get(URL, headers=headers, params={"offset": 10}).json()["items"] == []


def test_search_wildcards_are_literal(client, user_a, auth):
    headers = auth(user_a)
    create_contact(client, headers, first_name="100%_demo")
    create_contact(client, headers)
    page = client.get(URL, headers=headers, params={"q": "%_"}).json()
    assert [item["first_name"] for item in page["items"]] == ["100%_demo"]


def test_soft_deleted_contact_hidden(client, user_a, auth):
    headers = auth(user_a)
    contact = create_contact(client, headers)
    path = f"{URL}/{contact['id']}"
    response = client.delete(path, headers=headers)
    assert response.status_code == 204 and response.content == b""
    assert client.get(URL, headers=headers).json() == {
        "items": [],
        "total": 0,
        "limit": 25,
        "offset": 0,
    }
    for method in ["get", "patch", "delete"]:
        kwargs = {"json": {"first_name": "Resurrected"}} if method == "patch" else {}
        response = getattr(client, method)(path, headers=headers, **kwargs)
        assert response.status_code == 404
        assert response.json() == {"detail": "Contact not found"}
    with tenant_session(user_a.tenant_id) as session:
        assert session.get(Contact, contact["id"]).deleted_at is not None


@pytest.mark.parametrize(
    "query", ["limit=101", "limit=0", "offset=-1", "company_id=bad"]
)
def test_invalid_query_422(client, user_a, auth, query):
    assert client.get(f"{URL}?{query}", headers=auth(user_a)).status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {"first_name": ""},
        {"first_name": "x" * 101},
        {"first_name": None},
        {"last_name": ""},
        {"last_name": "x" * 101},
        {"last_name": None},
        {"email": "invalid"},
        {"phone": "x123"},
        {"phone": "1" * 33},
        {"phone": "123\n"},
        {"preferred_language": "fr"},
        {"preferred_language": None},
        {"custom": None},
        {"custom": {"county": "x" * 16384}},
        {"custom": {"county": "\u20ac" * 6000}},
        {"company_id": "invalid"},
    ],
)
def test_invalid_body_422(client, user_a, auth, body):
    headers = auth(user_a)
    contact = create_contact(client, headers)
    assert (
        client.post(
            URL,
            headers=headers,
            json={"first_name": "Ana", "last_name": "Demo", **body},
        ).status_code
        == 422
    )
    assert (
        client.patch(f"{URL}/{contact['id']}", headers=headers, json=body).status_code
        == 422
    )


def test_defaults_and_boundaries(client, user_a, auth):
    headers = auth(user_a)
    contact = create_contact(client, headers)
    assert contact["preferred_language"] == "en" and contact["custom"] == {}
    assert all(contact[field] is None for field in ["company_id", "phone", "email"])
    custom = {"county": "x" * (16384 - len(json.dumps({"county": ""})))}
    assert len(json.dumps(custom).encode()) == 16384
    contact = create_contact(
        client,
        headers,
        first_name="a" * 100,
        last_name="b" * 100,
        phone="1" * 32,
        custom=custom,
    )
    assert contact["custom"] == custom
    oversized = {"county": custom["county"] + "x"}
    assert len(json.dumps(oversized).encode()) == 16385
    for method, path, body in [
        ("post", URL, {"first_name": "Ana", "last_name": "Demo"}),
        ("patch", f"{URL}/{contact['id']}", {}),
    ]:
        response = getattr(client, method)(
            path, headers=headers, json={**body, "custom": oversized}
        )
        assert response.status_code == 422
        assert "16 KB" in response.json()["detail"][0]["msg"]


def test_permissions(client, user_a, viewer_a, auth):
    contact = create_contact(client, auth(user_a))
    path = f"{URL}/{contact['id']}"
    assert client.get(URL).status_code == 401
    for target in [URL, path]:
        assert client.get(target, headers=auth(viewer_a)).status_code == 200
        assert (
            client.get(target, headers=auth(user_a, permissions=[])).status_code == 403
        )
    for method, target in [("post", URL), ("patch", path), ("delete", path)]:
        kwargs = (
            {"json": {"first_name": "Ana", "last_name": "Demo"}}
            if method != "delete"
            else {}
        )
        for headers in [auth(viewer_a), auth(user_a, permissions=[])]:
            assert (
                getattr(client, method)(target, headers=headers, **kwargs).status_code
                == 403
            )


@pytest.mark.parametrize("operation", ["insert", "update"])
def test_database_rejects_cross_tenant_company_without_service(
    tenant_a, tenant_b, operation
):
    with tenant_session(tenant_b) as session:
        company = Company(tenant_id=tenant_b, name="Other tenant")
        session.add(company)
        session.flush()
        company_id = company.id
    with pytest.raises(IntegrityError) as error, tenant_session(tenant_a) as session:
        contact = Contact(tenant_id=tenant_a, first_name="Ana", last_name="Demo")
        session.add(contact)
        if operation == "update":
            session.flush()
        contact.company_id = company_id
        session.flush()
    assert error.value.orig.sqlstate == "23503"
    assert error.value.orig.diag.constraint_name == "fk_contacts_tenant_company"


def test_repo_explicit_tenant_filters(tenant_a, tenant_b):
    from app.contacts.repo import ContactRepo
    from app.contacts.schemas import ContactCreate, ContactUpdate

    with tenant_session(tenant_a) as session:
        own = ContactRepo(session, tenant_a)
        contact = own.create(ContactCreate(first_name="Ana", last_name="Demo"))
        other = ContactRepo(session, tenant_b)
        assert other.get(contact.id) is None
        assert other.list(None, 25, 0) == ([], 0)
        assert other.update(contact.id, ContactUpdate(first_name="Intrusion")) is None
        assert other.soft_delete(contact.id) is False
        assert own.get(contact.id).first_name == "Ana"
