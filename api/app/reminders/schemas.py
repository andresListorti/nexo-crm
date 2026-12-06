from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from app.packs.models import Label


class DealRef(BaseModel):
    id: UUID
    title: str


class ContactRef(BaseModel):
    id: UUID
    name: str


class ReminderOut(BaseModel):
    id: UUID
    kind: Literal["task_due", "rule"]
    rule_key: str | None
    label: Label | None
    due_on: date
    status: Literal["open", "done", "resolved"]
    snoozed_until: date | None
    deal: DealRef | None
    contact: ContactRef | None
    task_body: str | None


class ReminderList(BaseModel):
    today: date
    items: list[ReminderOut]


class ReminderCount(BaseModel):
    open: int


class DigestOut(BaseModel):
    date: date
    body: str | None
    provider: str | None
    model: str | None


class SnoozeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: Literal[1, 3, 7]

    @field_validator("days", mode="before")
    @classmethod
    def strict_days(cls, value):
        if type(value) is not int:
            raise ValueError("Days must be an integer")
        return value
