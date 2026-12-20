"""Application service for append-only audit log recording and querying."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.models import AuditLog, UserAccount


def record_audit(
    db: Session,
    *,
    actor: UserAccount,
    action: str,
    target_type: str,
    target_id: str,
    detail: str,
) -> AuditLog:
    """Stage an audit log entry inside the caller's active database transaction."""
    entry = AuditLog(
        created_at=datetime.now().isoformat(timespec="seconds"),
        actor_username=actor.username,
        actor_role=actor.role_code,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=detail,
    )
    db.add(entry)
    return entry


def list_audit_logs(
    db: Session,
    action: str | None = None,
    actor_username: str | None = None,
    limit: int = 200,
) -> list[AuditLog]:
    """Return audit logs in reverse chronological order with optional filters."""
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip().upper())
    if actor_username:
        stmt = stmt.where(AuditLog.actor_username == actor_username.strip())
    stmt = stmt.order_by(AuditLog.log_id.desc()).limit(limit)
    return list(db.scalars(stmt).all())
