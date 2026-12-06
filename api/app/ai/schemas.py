from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["en", "es"]
Channel = Literal["email", "sms", "call"]


class DealBrief(BaseModel):
    title: str
    stage_label: str
    amount_cents: int | None
    currency: str | None
    outcome: str | None


class ActivityBrief(BaseModel):
    type: str
    body: str | None
    at: datetime


class ContactContext(BaseModel):
    first_name: str
    last_name: str | None
    preferred_language: Language
    company_name: str | None
    pack_key: str
    custom: dict
    deals: list[DealBrief]
    recent_activities: list[ActivityBrief]


class SummaryOut(BaseModel):
    summary: str = Field(max_length=1200)
    key_points: list[str] = Field(max_length=5)


class FollowupOut(BaseModel):
    subject: str | None = Field(max_length=150)
    body: str = Field(max_length=2000)
    language: Language


class ScoreOut(BaseModel):
    score: int = Field(ge=0, le=100)
    reasons: list[str] = Field(min_length=1, max_length=5)


class DigestItem(BaseModel):
    label: str
    target: str
    due_on: date
    overdue: bool


class DigestContext(BaseModel):
    language: Language
    pack_key: str
    today: date
    items: list[DigestItem] = Field(default_factory=list, max_length=20)
    moved_deals: list[str] = Field(default_factory=list, max_length=10)


class DigestOut(BaseModel):
    body: str = Field(max_length=1500)
