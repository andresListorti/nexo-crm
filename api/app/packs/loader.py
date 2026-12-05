import math
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from uuid import UUID

import yaml
from fastapi import HTTPException

from app.db import tenant_session
from app.packs.models import Entity, Pack
from app.tenancy.models import Tenant


class CustomFieldError(ValueError):
    def __init__(self, field: str, message: str):
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


@lru_cache
def load_packs() -> dict[str, Pack]:
    packs = {}
    for path in sorted(Path(__file__).parent.glob("*.yaml")):
        pack = Pack.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if pack.key != path.stem:
            raise ValueError(f"Pack key '{pack.key}' must match filename '{path.stem}'")
        if pack.key in packs:
            raise ValueError(f"Duplicate pack key '{pack.key}'")
        packs[pack.key] = pack
    if not packs:
        raise ValueError("No vertical packs found")
    return packs


def get_pack(key: str) -> Pack:
    return load_packs()[key]


def get_tenant_pack(tenant_id: UUID) -> Pack:
    with tenant_session(tenant_id) as session:
        tenant = session.get(Tenant, tenant_id)
        if tenant is None:
            raise HTTPException(status_code=404, detail="Tenant not found")
        return get_pack(tenant.pack_key)


def validate_custom(pack: Pack, entity: Entity, data: dict) -> dict:
    fields = {field.key: field for field in pack.fields.get(entity, [])}
    normalized = {}
    for key, value in data.items():
        if key not in fields:
            raise CustomFieldError(key, "Unknown custom field")
        field = fields[key]
        match field.type:
            case "string":
                valid = isinstance(value, str)
            case "number":
                valid = type(value) in (int, float) and (
                    not isinstance(value, float) or math.isfinite(value)
                )
            case "boolean":
                valid = type(value) is bool
            case "enum":
                valid = isinstance(value, str) and value in field.options
            case "date":
                valid = type(value) is date
                if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    try:
                        value = date.fromisoformat(value)
                        valid = True
                    except ValueError:
                        pass
                if valid:
                    value = value.isoformat()
        if not valid:
            message = (
                f"Expected one of: {', '.join(field.options)}"
                if field.type == "enum"
                else f"Expected {field.type}"
            )
            raise CustomFieldError(key, message)
        normalized[key] = value
    for key, field in fields.items():
        if field.required and key not in data:
            raise CustomFieldError(key, "Required custom field is missing")
    return normalized
