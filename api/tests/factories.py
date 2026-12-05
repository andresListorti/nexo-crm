from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

from app.auth.tokens import DEV_AUDIENCE, DEV_ISSUER, TENANT_CLAIM
from app.config import get_settings


def make_token(
    sub: str,
    tenant_id: UUID | None,
    permissions: list[str],
    *,
    iss=DEV_ISSUER,
    aud=DEV_AUDIENCE,
    exp_delta=timedelta(minutes=5),
    key=None,
) -> str:
    claims = {
        "sub": sub,
        "iss": iss,
        "aud": aud,
        "exp": datetime.now(UTC) + exp_delta,
        "permissions": permissions,
    }
    if tenant_id is not None:
        claims[TENANT_CLAIM] = str(tenant_id)
    if key is None:
        key = (get_settings().dev_keys_dir / "private.pem").read_bytes()
    return jwt.encode(claims, key, algorithm="RS256")
