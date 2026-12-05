from functools import lru_cache
from uuid import UUID

import jwt
from jwt import PyJWKClient

from app.config import Settings

TENANT_CLAIM = "https://nexo-crm.dev/tenant_id"
DEV_ISSUER = "nexo-dev"
DEV_AUDIENCE = "nexo-api"


class AuthError(Exception):
    """A bearer token could not be authenticated."""


@lru_cache(maxsize=32)
def _jwks_client(domain: str) -> PyJWKClient:
    return PyJWKClient(f"https://{domain}/.well-known/jwks.json")


def verify_token(token: str, settings: Settings) -> dict:
    try:
        if jwt.get_unverified_header(token).get("alg") != "RS256":
            raise AuthError
        # Unverified claims select a verifier, never establish identity or tenancy.
        unverified = jwt.decode(token, options={"verify_signature": False})
        issuer = unverified.get("iss")
        if issuer == DEV_ISSUER:
            if settings.app_env == "prod":
                raise AuthError
            key = (settings.dev_keys_dir / "public.pem").read_bytes()
            audience = DEV_AUDIENCE
        else:
            issuer = f"https://{settings.auth0_domain}/"
            if (
                not settings.auth0_domain
                or not settings.auth0_audience
                or unverified.get("iss") != issuer
            ):
                raise AuthError
            key = (
                _jwks_client(settings.auth0_domain).get_signing_key_from_jwt(token).key
            )
            audience = settings.auth0_audience

        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["sub", "iss", "aud", "exp", TENANT_CLAIM]},
        )
        if not isinstance(claims["sub"], str) or not claims["sub"]:
            raise AuthError
        tenant = claims[TENANT_CLAIM]
        if not isinstance(tenant, str):
            raise AuthError
        UUID(tenant)
        permissions = claims.get("permissions", [])
        if not isinstance(permissions, list) or any(
            not isinstance(permission, str) for permission in permissions
        ):
            raise AuthError
        return claims
    except (jwt.PyJWTError, OSError, ValueError, TypeError) as exc:
        raise AuthError("Not authenticated") from exc
