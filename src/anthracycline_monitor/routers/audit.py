"""Read-only audit log endpoints (/api/v1/audit-logs, administrator only)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from anthracycline_monitor.core.dependencies import DbSession, require_roles
from anthracycline_monitor.schemas import AuditLogResponse
from anthracycline_monitor.services import audit_service

router = APIRouter(
    prefix="/audit-logs",
    tags=["Audit Logs"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("", response_model=list[AuditLogResponse])
def list_audit_logs(
    db: DbSession,
    action: Annotated[str | None, Query()] = None,
    actor_username: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
):
    """Inspect append-only clinical and security audit logs."""
    return audit_service.list_audit_logs(
        db=db,
        action=action,
        actor_username=actor_username,
        limit=limit,
    )
