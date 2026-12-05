from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Channel = Literal["call", "sms", "email"]
ConsentStatus = Literal["granted", "revoked"]
CurrentStatus = Literal["granted", "revoked", "none"]


class ConsentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Channel
    status: ConsentStatus
    source: str = Field(min_length=1, max_length=100)


class ConsentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contact_id: UUID
    channel: Channel
    status: ConsentStatus
    source: str
    captured_at: datetime
    captured_by: UUID


class ConsentHistory(BaseModel):
    current: dict[Channel, CurrentStatus]
    history: list[ConsentOut]
