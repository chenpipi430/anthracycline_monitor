"""SQLAlchemy ORM model for chemotherapy administration records."""

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from anthracycline_monitor.core.database import Base


class Administration(Base):
    """Individual chemotherapy administration records."""

    __tablename__ = "administrations"

    admin_id: Mapped[str] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.patient_id"))
    drug_code: Mapped[str] = mapped_column(ForeignKey("drug_rules.drug_code"))
    admin_date: Mapped[str]
    dose_mg: Mapped[float]
    bsa_used: Mapped[float]
    equiv_dose_mg_m2: Mapped[float]
