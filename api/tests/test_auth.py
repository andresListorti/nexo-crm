from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Annotated

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, Request

from app.auth.deps import Principal, get_principal, require
from app.auth.roles import ROLE_PERMISSIONS
from app.auth.tokens import DEV_AUDIENCE, DEV_ISSUER, TENANT_CLAIM
from tests.factories import make_token


def assert_denied(response, status):
    assert response.status_code == status
    assert response.json() == {
        "detail": "Not authenticated" if status == 401 else "Forbidden"
    }
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "override",
    [
        {"aud": "other"},
        {"iss": "https://evil/"},
        {"exp_delta": timedelta(minutes=-1)},
        {"key": "other_key"},
    ],
)
def test_bad_tokens_401(client, user_a, override):
    if override.get("key") == "other_key":
        override = {
            "key": rsa.generate_private_key(public_exponent=65537, key_size=2048)
        }
    token = make_token(user_a.auth0_sub, user_a.tenant_id, [], **override)
    assert_denied(
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}), 401
    )


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer", "Bearer invalid"])
def test_missing_or_malformed_bearer_401(client, header):
    headers = {} if header is None else {"Authorization": header}
    assert_denied(client.get("/api/v1/me", headers=headers), 401)


@pytest.mark.parametrize("algorithm", ["HS256", "none"])
def test_algorithm_confusion_rejected_401(client, user_a, algorithm):
    claims = {
        "sub": user_a.auth0_sub,
        TENANT_CLAIM: str(user_a.tenant_id),
        "permissions": [],
        "iss": DEV_ISSUER,
        "aud": DEV_AUDIENCE,
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    token = jwt.encode(
        claims,
        "test-only-secret-with-at-least-32-bytes" if algorithm == "HS256" else "",
        algorithm=algorithm,
    )
    assert_denied(
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}), 401
    )


def test_unknown_user_403(client, tenant_a):
    token = make_token("auth0|unknown", tenant_a, [])
    assert_denied(
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}), 403
    )


def test_tenant_claim_mismatch_403(client, user_a, tenant_b):
    token = make_token(user_a.auth0_sub, tenant_b, [])
    assert_denied(
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}), 403
    )


@pytest.mark.parametrize("user_fixture", ["user_a", "user_b", "viewer_a"])
def test_me_ok(client, request, auth, user_fixture):
    user = request.getfixturevalue(user_fixture)
    response = client.get("/api/v1/me", headers=auth(user))
    assert response.status_code == 200
    assert response.json() == {
        "sub": user.auth0_sub,
        "user_id": str(user.id),
        "tenant_id": str(user.tenant_id),
        "role": user.role,
        "permissions": sorted(ROLE_PERMISSIONS[user.role]),
    }
    assert response.headers["cache-control"] == "no-store"


def test_dev_issuer_rejected_in_prod(prod_client, user_a, auth):
    assert_denied(prod_client.get("/api/v1/me", headers=auth(user_a)), 401)


@pytest.mark.parametrize(
    "patch",
    [
        {TENANT_CLAIM: None},
        {TENANT_CLAIM: "invalid"},
        {TENANT_CLAIM: 123},
        {"sub": None},
        {"sub": ""},
        {"sub": 123},
        {"exp": None},
        {"permissions": "companies:write"},
        {"permissions": [123]},
        {"permissions": None},
    ],
)
def test_invalid_claims_401(client, user_a, auth_settings, patch):
    token = make_token(user_a.auth0_sub, user_a.tenant_id, [])
    claims = jwt.decode(token, options={"verify_signature": False})
    claims.update(patch)
    token = jwt.encode(
        claims,
        (auth_settings.dev_keys_dir / "private.pem").read_bytes(),
        algorithm="RS256",
    )
    assert_denied(
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}), 401
    )


@pytest.mark.parametrize("claim", ["sub", "exp", "iss", "aud", TENANT_CLAIM])
def test_required_claims_401(client, user_a, auth_settings, claim):
    claims = jwt.decode(
        make_token(user_a.auth0_sub, user_a.tenant_id, []),
        options={"verify_signature": False},
    )
    del claims[claim]
    token = jwt.encode(
        claims,
        (auth_settings.dev_keys_dir / "private.pem").read_bytes(),
        algorithm="RS256",
    )
    assert_denied(
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}), 401
    )


def test_permissions_come_from_token_and_state_is_populated(client, user_a):
    @client.app.get("/test-auth-state")
    def state(
        request: Request, principal: Annotated[Principal, Depends(get_principal)]
    ):
        return {
            "sub": request.state.principal_sub,
            "permissions": sorted(principal.permissions),
        }

    token = make_token(user_a.auth0_sub, user_a.tenant_id, ["contacts:read"])
    response = client.get(
        "/test-auth-state", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.json() == {
        "sub": user_a.auth0_sub,
        "permissions": ["contacts:read"],
    }


@pytest.mark.parametrize(
    "permissions,status",
    [([], 403), (["contacts:read"], 403), (["companies:write"], 200)],
)
def test_require_permission(client, user_a, permissions, status):
    @client.app.get("/test-permission")
    def protected(principal: Annotated[Principal, Depends(require("companies:write"))]):
        return {"sub": principal.sub}

    token = make_token(user_a.auth0_sub, user_a.tenant_id, permissions)
    response = client.get(
        "/test-permission", headers={"Authorization": f"Bearer {token}"}
    )
    if status == 403:
        assert_denied(response, status)
    else:
        assert response.status_code == status


def test_role_permissions():
    reads = {"companies:read", "contacts:read", "deals:read", "reminders:read"}
    agent = reads | {
        "companies:write", "contacts:write", "deals:write", "ai:use", "reminders:write"
    }
    assert ROLE_PERMISSIONS == {
        "admin": frozenset(agent | {"users:admin", "audit:read"}),
        "agent": frozenset(agent),
        "viewer": frozenset(reads),
    }


def test_auth0_verification_uses_cached_jwks(
    prod_client, user_a, auth_settings, monkeypatch
):
    from app.auth import tokens

    tokens._jwks_client.cache_clear()

    calls = []
    public_key = (auth_settings.dev_keys_dir / "public.pem").read_bytes()

    class LocalJWKClient:
        def __init__(self, uri):
            calls.append(uri)

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public_key)

    monkeypatch.setattr(tokens, "PyJWKClient", LocalJWKClient)
    token = make_token(
        user_a.auth0_sub,
        user_a.tenant_id,
        ["contacts:read"],
        iss="https://test.auth0.example/",
        aud="https://api.test.example",
    )
    for _ in range(2):
        response = prod_client.get(
            "/api/v1/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
    assert calls == ["https://test.auth0.example/.well-known/jwks.json"]


def test_jwks_failure_is_401(prod_client, user_a, monkeypatch):
    from app.auth import tokens

    tokens._jwks_client.cache_clear()

    class UnavailableJWKClient:
        def __init__(self, uri):
            pass

        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientError("Unavailable")

    monkeypatch.setattr(tokens, "PyJWKClient", UnavailableJWKClient)
    token = make_token(
        user_a.auth0_sub,
        user_a.tenant_id,
        [],
        iss="https://test.auth0.example/",
        aud="https://api.test.example",
    )
    assert_denied(
        prod_client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}), 401
    )


def test_missing_dev_key_is_401(client, user_a, auth, auth_settings, tmp_path):
    headers = auth(user_a)
    auth_settings.dev_keys_dir = tmp_path
    assert_denied(client.get("/api/v1/me", headers=headers), 401)
