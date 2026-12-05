from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Body = Annotated[str, Field(max_length=10000)]


class ActivityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["note", "call", "email", "task"]
    contact_id: UUID | None = None
    deal_id: UUID | None = None
    body: Body
    due_at: AwareDatetime | None = None
    done_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def require_target(self) -> Self:
        if self.contact_id is None and self.deal_id is None:
            raise ValueError("A contact or deal is required")
        return self


class ActivityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Body | None = None
    due_at: AwareDatetime | None = None
    done_at: AwareDatetime | None = None

    @field_validator("body", mode="before")
    @classmethod
    def reject_null_body(cls, value):
        if value is None:
            raise ValueError("Body cannot be null")
        return value


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contact_id: UUID | None
    deal_id: UUID | None
    type: Literal["note", "call", "email", "task", "stage_change"]
    body: str
    due_at: datetime | None
    done_at: datetime | None
    author_user_id: UUID
    consent_warning: bool
    created_at: datetime
    updated_at: datetime
