"""SQLAlchemy ORM models for patients and BSA body measurements."""

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from anthracycline_monitor.core.database import Base


class Patient(Base):
    """Patient demographics and optional personalized risk thresholds."""

    __tablename__ = "patients"

    patient_id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    age: Mapped[int]
    sex: Mapped[str]
    custom_moderate_limit: Mapped[float | None] = mapped_column(default=None)
    custom_high_limit: Mapped[float | None] = mapped_column(default=None)
    custom_max_limit: Mapped[float | None] = mapped_column(default=None)
    risk_note: Mapped[str | None] = mapped_column(default=None)


class BodyMeasurement(Base):
    """Height, weight, and calculated BSA records for a patient."""

    __tablename__ = "body_measurements"

    measurement_id: Mapped[str] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.patient_id"))
    measured_date: Mapped[str]
    height_cm: Mapped[float]
    weight_kg: Mapped[float]
    bsa: Mapped[float]
    formula_used: Mapped[str] = mapped_column(default="Mosteller")
