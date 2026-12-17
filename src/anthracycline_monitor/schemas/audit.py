"""Pydantic schemas for read-only audit log inspection."""

from pydantic import BaseModel, ConfigDict


class AuditLogResponse(BaseModel):
    """Serialized append-only audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    log_id: int
    created_at: str
    actor_username: str
    actor_role: str
    action: str
    target_type: str
    target_id: str
    detail: str
