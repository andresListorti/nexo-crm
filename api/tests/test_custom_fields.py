from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.db import admin_session
from app.packs.loader import get_pack
from app.packs.models import FieldDef
from app.tenancy.models import Tenant


@pytest.fixture(params=["companies", "contacts"])
def entity(request):
    return request.param


def payload(entity, custom):
    names = (
        {"name": "Demo"}
        if entity == "companies"
        else {"first_name": "Demo", "last_name": "Person"}
    )
    return {**names, "custom": custom}


@pytest.fixture
def required_field(entity, monkeypatch):
    key = "company" if entity == "companies" else "contact"
    field = FieldDef(
        key="started", type="date", required=True,
        label={"en": "Started", "es": "Inicio"},
    )
    monkeypatch.setitem(get_pack("insurance_fl").fields, key, [field])


@pytest.mark.parametrize(
    "custom,field",
    [({"unknown": True}, "unknown"), ({"started": 42}, "started"), ({}, "started")],
)
@pytest.mark.parametrize("operation", ["create", "update"])
def test_invalid_custom_fields_are_rejected(
    client, user_a, auth, entity, required_field, custom, field, operation
):
    url = f"/api/v1/{entity}"
    headers = auth(user_a)
    if operation == "update":
        created = client.post(
            url, headers=headers, json=payload(entity, {"started": "2027-01-02"})
        )
        assert created.status_code == 201
        url += "/" + created.json()["id"]
        response = client.patch(url, headers=headers, json={"custom": custom})
    else:
        response = client.post(url, headers=headers, json=payload(entity, custom))
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "custom", field]
    assert error["msg"]
    if operation == "update":
        assert client.get(url, headers=headers).json()["custom"] == {
            "started": "2027-01-02"
        }


def test_valid_custom_and_patch_without_custom(
    client, user_a, auth, entity, required_field
):
    headers = auth(user_a)
    response = client.post(
        f"/api/v1/{entity}", headers=headers,
        json=payload(entity, {"started": "2027-01-02"}),
    )
    assert response.status_code == 201
    url = f"/api/v1/{entity}/{response.json()['id']}"
    response = client.patch(url, headers=headers, json={})
    assert response.status_code == 200
    assert response.json()["custom"] == {"started": "2027-01-02"}
    response = client.patch(
        url, headers=headers, json={"custom": {"started": "2028-02-03"}}
    )
    assert response.status_code == 200
    assert response.json()["custom"] == {"started": "2028-02-03"}


def test_each_tenant_uses_its_own_pack(client, user_a, user_b, auth, entity, monkeypatch):
    with admin_session() as session:
        session.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(user_b.tenant_id)},
        )
        session.get(Tenant, user_b.tenant_id).pack_key = "law_intake"
    custom = {"county": "Miami-Dade"}
    if entity == "companies":
        # Shipped packs have no company fields; exercise a configurable schema.
        monkeypatch.setitem(get_pack("law_intake").fields, "company", [
            FieldDef(key="practice_area", type="string", label={"en": "Area", "es": "Area"})
        ])
        custom = {"practice_area": "family"}
    response = client.post(
        f"/api/v1/{entity}", headers=auth(user_a), json=payload(entity, custom)
    )
    assert response.status_code == (201 if entity == "contacts" else 422)
    response = client.post(
        f"/api/v1/{entity}", headers=auth(user_b), json=payload(entity, custom)
    )
    assert response.status_code == (422 if entity == "contacts" else 201)
    if entity == "contacts":
        assert response.json()["detail"][0]["loc"] == ["body", "custom", "county"]
    valid = {"practice_area": "family"}
    response = client.post(
        f"/api/v1/{entity}", headers=auth(user_b), json=payload(entity, valid)
    )
    assert response.status_code == 201


class TestServiceValidation:
    @pytest.fixture(autouse=True)
    def clean_db(self):
        # These service tests deliberately need neither PostgreSQL nor auth keys.
        pass

    @pytest.mark.parametrize("entity", ["company", "contact"])
    @pytest.mark.parametrize("operation", ["create", "update"])
    @pytest.mark.parametrize("pack_key", ["insurance_fl", "law_intake"])
    @pytest.mark.parametrize(
        "custom,field",
        [({"unknown": 1}, "unknown"), ({"started": 42}, "started"), ({}, "started")],
    )
    def test_invalid_field_rejected_before_write(
        self, entity, operation, monkeypatch, pack_key, custom, field
    ):
        from app.companies import service as companies
        from app.companies.schemas import CompanyCreate, CompanyUpdate
        from app.contacts import service as contacts
        from app.contacts.schemas import ContactCreate, ContactUpdate

        module = companies if entity == "company" else contacts
        service_type = companies.CompanyService if entity == "company" else contacts.ContactService
        create_type = CompanyCreate if entity == "company" else ContactCreate
        update_type = CompanyUpdate if entity == "company" else ContactUpdate
        repo = Mock()
        repo.create.side_effect = AssertionError("Invalid custom reached repository write")
        repo.update.side_effect = AssertionError("Invalid custom reached repository write")
        repo.session.get.return_value = Tenant(pack_key=pack_key)
        monkeypatch.setitem(get_pack(pack_key).fields, entity, [
            FieldDef(
                key="started", type="date", required=True,
                label={"en": "Started", "es": "Inicio"},
            )
        ])
        service = service_type(repo)
        monkeypatch.setattr(module, "record", Mock())
        monkeypatch.setattr(module, "current_principal", Mock())
        service.get = Mock(return_value=Mock(model_dump=Mock(return_value={})))
        values = payload("companies" if entity == "company" else "contacts", custom)
        data = create_type(**values) if operation == "create" else update_type(custom=custom)
        with pytest.raises(HTTPException) as error:
            if operation == "create":
                service.create(data)
            else:
                service.update(Mock(), data)
        assert error.value.status_code == 422
        assert error.value.detail[0]["loc"] == ["body", "custom", field]
        repo.session.get.assert_called_once_with(Tenant, repo.tenant_id)
        repo.create.assert_not_called()
        repo.update.assert_not_called()
