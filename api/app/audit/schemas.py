from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_user_id: UUID | None
    action: str
    entity: str
    entity_id: UUID | None
    diff: dict
    at: datetime
