"""SQLAlchemy ORM model for append-only clinical and security audit logs."""

from sqlalchemy.orm import Mapped, mapped_column

from anthracycline_monitor.core.database import Base


class AuditLog(Base):
    """Immutable audit trail for sensitive clinical and account actions."""

    __tablename__ = "audit_logs"

    log_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[str]
    actor_username: Mapped[str]
    actor_role: Mapped[str]
    action: Mapped[str]
    target_type: Mapped[str]
    target_id: Mapped[str]
    detail: Mapped[str]
