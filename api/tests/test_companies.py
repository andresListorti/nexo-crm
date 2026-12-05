import json
from uuid import uuid4

import pytest

from app.companies.models import Company
from app.db import tenant_session

URL = "/api/v1/companies"


def create_company(client, headers, **values):
    response = client.post(URL, headers=headers, json={"name": "Acme", **values})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_get_and_update(client, user_a, auth):
    headers = auth(user_a)
    company = create_company(
        client, headers, website="https://acme.example/", custom={"sector": "demo"}
    )
    assert set(company) == {
        "id", "name", "website", "custom", "created_at", "updated_at"
    }
    assert company["name"] == "Acme"
    assert company["website"] == "https://acme.example/"
    assert company["custom"] == {"sector": "demo"}
    assert company["created_at"] and company["updated_at"]
    path = f"{URL}/{company['id']}"
    assert client.get(path, headers=headers).json() == company
    response = client.patch(path, headers=headers, json={"name": "Renamed"})
    assert response.status_code == 200
    updated = response.json()
    assert updated["name"] == "Renamed"
    assert updated["website"] == company["website"]
    assert updated["custom"] == company["custom"]
    assert updated["created_at"] == company["created_at"]
    assert updated["updated_at"] >= company["updated_at"]
    assert client.get(path, headers=headers).json() == updated
    response = client.patch(path, headers=headers, json={"website": None, "custom": {}})
    assert response.status_code == 200
    assert response.json()["website"] is None
    assert response.json()["custom"] == {}


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_other_tenant_gets_404(client, user_a, user_b, auth, method):
    company = create_company(client, auth(user_a))
    kwargs = {"json": {"name": "Intrusion"}} if method == "patch" else {}
    response = getattr(client, method)(
        f"{URL}/{company['id']}", headers=auth(user_b), **kwargs
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Company not found"}
    assert client.get(f"{URL}/{company['id']}", headers=auth(user_a)).json() == company


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_missing_company_404(client, user_a, auth, method):
    kwargs = {"json": {"name": "Missing"}} if method == "patch" else {}
    response = getattr(client, method)(
        f"{URL}/{uuid4()}", headers=auth(user_a), **kwargs
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Company not found"}


def test_list_only_own_tenant_search_and_pagination(client, user_a, user_b, auth):
    headers = auth(user_a)
    for name in ["Zulu", "Acme Two", "Acme One"]:
        create_company(client, headers, name=name)
    create_company(client, auth(user_b), name="Acme Other Tenant")
    response = client.get(URL, headers=headers)
    assert response.status_code == 200
    page = response.json()
    assert [item["name"] for item in page["items"]] == ["Acme One", "Acme Two", "Zulu"]
    assert (page["total"], page["limit"], page["offset"]) == (3, 25, 0)
    page = client.get(URL, headers=headers, params={"q": "aCmE", "limit": 1, "offset": 1}).json()
    assert [item["name"] for item in page["items"]] == ["Acme Two"]
    assert (page["total"], page["limit"], page["offset"]) == (2, 1, 1)
    page = client.get(URL, headers=headers, params={"q": "Acme", "offset": 10}).json()
    assert page["items"] == [] and page["total"] == 2
    assert client.get(URL, headers=headers, params={"q": "missing"}).json()["total"] == 0


def test_search_treats_wildcards_as_literal_characters(client, user_a, auth):
    headers = auth(user_a)
    create_company(client, headers, name="100%_demo")
    create_company(client, headers, name="Other")
    page = client.get(URL, headers=headers, params={"q": "%_"}).json()
    assert [item["name"] for item in page["items"]] == ["100%_demo"]


@pytest.mark.parametrize("qs", ["limit=101", "limit=0", "limit=-1", "offset=-1"])
def test_bad_pagination_422(client, user_a, auth, qs):
    assert client.get(f"{URL}?{qs}", headers=auth(user_a)).status_code == 422


def test_soft_deleted_hidden(client, user_a, auth):
    headers = auth(user_a)
    company = create_company(client, headers)
    path = f"{URL}/{company['id']}"
    response = client.delete(path, headers=headers)
    assert response.status_code == 204 and response.content == b""
    assert client.get(URL, headers=headers).json() == {
        "items": [], "total": 0, "limit": 25, "offset": 0
    }
    for method in ["get", "patch", "delete"]:
        kwargs = {"json": {"name": "Resurrected"}} if method == "patch" else {}
        response = getattr(client, method)(path, headers=headers, **kwargs)
        assert response.status_code == 404
        assert response.json() == {"detail": "Company not found"}
    with tenant_session(user_a.tenant_id) as session:
        stored = session.get(Company, company["id"])
        assert stored is not None and stored.deleted_at is not None


def test_viewer_can_read_but_cannot_write(client, user_a, viewer_a, auth):
    company = create_company(client, auth(user_a))
    headers = auth(viewer_a)
    path = f"{URL}/{company['id']}"
    assert client.get(URL, headers=headers).status_code == 200
    assert client.get(path, headers=headers).status_code == 200
    for method, target in [("post", URL), ("patch", path), ("delete", path)]:
        kwargs = {"json": {"name": "Forbidden"}} if method != "delete" else {}
        response = getattr(client, method)(target, headers=headers, **kwargs)
        assert response.status_code == 403
        assert response.json() == {"detail": "Forbidden"}


@pytest.mark.parametrize("method", ["get", "post", "patch", "delete"])
def test_permissions_required(client, user_a, auth, method):
    company = create_company(client, auth(user_a))
    path = URL if method == "post" else f"{URL}/{company['id']}"
    kwargs = {"json": {"name": "Forbidden"}} if method in {"post", "patch"} else {}
    response = getattr(client, method)(path, headers=auth(user_a, permissions=[]), **kwargs)
    assert response.status_code == 403
    assert client.get(URL, headers=auth(user_a, permissions=[])).status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"name": ""},
        {"name": "x" * 201},
        {"name": None},
        {"custom": {"value": "x" * 16384}},
        {"custom": {"value": "\u20ac" * 6000}},
        {"custom": None},
        {"website": "not-a-url"},
        {"website": "https://example.test/" + "x" * 300},
        {"website": "https://example.test/" + "\u00e9" * 100},
    ],
)
def test_invalid_input_422_on_create_and_update(client, user_a, auth, body):
    headers = auth(user_a)
    company = create_company(client, headers)
    assert client.post(URL, headers=headers, json={"name": "Acme", **body}).status_code == 422
    assert client.patch(f"{URL}/{company['id']}", headers=headers, json=body).status_code == 422


def test_input_size_boundaries_and_defaults(client, user_a, auth):
    headers = auth(user_a)
    custom = {"value": "x" * (16384 - len(json.dumps({"value": ""})))}
    assert len(json.dumps(custom).encode()) == 16384
    company = create_company(client, headers, name="x" * 200, custom=custom)
    assert company["custom"] == custom
    assert company["website"] is None
    default = create_company(client, headers)
    assert default["custom"] == {}
    assert client.patch(f"{URL}/{default['id']}", headers=headers, json={}).status_code == 200


def test_body_over_one_mb_413(client, user_a, auth):
    response = client.post(
        URL, headers=auth(user_a), json={"name": "Acme", "custom": {"data": "x" * 1048576}}
    )
    assert response.status_code == 413


def test_missing_token_401(client):
    assert client.get(URL).status_code == 401


def test_repo_filters_tenant_even_when_session_can_see_company(tenant_a, tenant_b):
    from app.companies.repo import CompanyRepo
    from app.companies.schemas import CompanyCreate, CompanyUpdate

    with tenant_session(tenant_a) as session:
        own = CompanyRepo(session, tenant_a)
        company = own.create(CompanyCreate(name="Own Company"))
        other = CompanyRepo(session, tenant_b)
        assert other.get(company.id) is None
        assert other.list(None, 25, 0) == ([], 0)
        assert other.update(company.id, CompanyUpdate(name="Intrusion")) is None
        assert other.soft_delete(company.id) is False
        assert own.get(company.id).name == "Own Company"
