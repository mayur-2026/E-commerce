from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ORMBaseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MessageResponse(BaseModel):
    message: str


class AuditLogResponse(ORMBaseModel):
    id: str
    agent_key_id: str | None
    actor_type: str
    action: str
    resource_type: str | None
    resource_id: str | None
    outcome: str
    details: dict
    ip_address: str | None
    created_at: datetime
