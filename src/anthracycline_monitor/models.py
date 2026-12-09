"""SQLAlchemy ORM models for the 4-table clinical monitoring schema."""

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from anthracycline_monitor.database import Base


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


class DrugRule(Base):
    """Anthracycline conversion factors and standard cumulative limits."""

    __tablename__ = "drug_rules"

    drug_code: Mapped[str] = mapped_column(primary_key=True)
    drug_name: Mapped[str]
    equiv_factor: Mapped[float]
    moderate_limit: Mapped[float] = mapped_column(default=250.0)
    high_limit: Mapped[float] = mapped_column(default=400.0)
    max_limit: Mapped[float] = mapped_column(default=550.0)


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
