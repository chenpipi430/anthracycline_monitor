"""SQLAlchemy ORM model for anthracycline drug conversion rules."""

from sqlalchemy.orm import Mapped, mapped_column

from anthracycline_monitor.core.database import Base


class DrugRule(Base):
    """Anthracycline conversion factors and standard cumulative limits."""

    __tablename__ = "drug_rules"

    drug_code: Mapped[str] = mapped_column(primary_key=True)
    drug_name: Mapped[str]
    equiv_factor: Mapped[float]
    moderate_limit: Mapped[float] = mapped_column(default=250.0)
    high_limit: Mapped[float] = mapped_column(default=400.0)
    max_limit: Mapped[float] = mapped_column(default=550.0)
