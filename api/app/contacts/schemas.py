from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
)

from app.companies.schemas import validate_custom

ContactName = Annotated[str, Field(min_length=1, max_length=100)]
ContactPhone = Annotated[str, Field(max_length=32, pattern=r"^[+0-9 ()-]*\z")]
ContactCustom = Annotated[dict, AfterValidator(validate_custom)]


class ContactCreate(BaseModel):
    first_name: ContactName
    last_name: ContactName
    email: EmailStr | None = None
    phone: ContactPhone | None = None
    preferred_language: Literal["en", "es"] = "en"
    company_id: UUID | None = None
    custom: ContactCustom = Field(default_factory=dict)


class ContactUpdate(BaseModel):
    first_name: ContactName | None = None
    last_name: ContactName | None = None
    email: EmailStr | None = None
    phone: ContactPhone | None = None
    preferred_language: Literal["en", "es"] | None = None
    company_id: UUID | None = None
    custom: ContactCustom | None = None

    @field_validator(
        "first_name", "last_name", "preferred_language", "custom", mode="before"
    )
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID | None
    first_name: str
    last_name: str
    email: EmailStr | None
    phone: str | None
    preferred_language: Literal["en", "es"]
    custom: dict
    created_at: datetime
    updated_at: datetime
