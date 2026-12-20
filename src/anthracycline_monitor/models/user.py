"""SQLAlchemy ORM model for clinical staff user accounts."""

from sqlalchemy.orm import Mapped, mapped_column

from anthracycline_monitor.core.database import Base


class UserAccount(Base):
    """Authenticated physician or system administrator account."""

    __tablename__ = "users"

    username: Mapped[str] = mapped_column(primary_key=True)
    password_hash: Mapped[str]
    display_name: Mapped[str]
    role: Mapped[str]
    role_code: Mapped[str] = mapped_column(default="physician")
    department: Mapped[str]
