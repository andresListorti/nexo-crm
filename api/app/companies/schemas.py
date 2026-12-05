import json
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    UrlConstraints,
    field_validator,
)


def validate_custom(value: dict) -> dict:
    if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > 16_384:
        raise ValueError("Custom must not exceed 16 KB as JSON")
    return value


def validate_website(value: HttpUrl) -> HttpUrl:
    if len(str(value)) > 300:
        raise ValueError("Website must not exceed 300 characters")
    return value


CompanyName = Annotated[str, Field(min_length=1, max_length=200)]
CompanyWebsite = Annotated[
    HttpUrl, UrlConstraints(max_length=300), AfterValidator(validate_website)
]
CompanyCustom = Annotated[dict, AfterValidator(validate_custom)]


class CompanyCreate(BaseModel):
    name: CompanyName
    website: CompanyWebsite | None = None
    custom: CompanyCustom = Field(default_factory=dict)


class CompanyUpdate(BaseModel):
    name: CompanyName | None = None
    website: CompanyWebsite | None = None
    custom: CompanyCustom | None = None

    @field_validator("name", "custom", mode="before")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    website: HttpUrl | None
    custom: dict
    created_at: datetime
    updated_at: datetime
