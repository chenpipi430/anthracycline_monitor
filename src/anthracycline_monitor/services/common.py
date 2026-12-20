"""Shared internal helpers for application service modules."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.domain import ResourceNotFoundError
from anthracycline_monitor.models import BodyMeasurement, DrugRule, Patient


def generate_next_id(existing_ids: list[str], prefix: str) -> str:
    """Generate the next sequential string identifier (e.g., M001, A001)."""
    numbers = [
        int(item[len(prefix) :])
        for item in existing_ids
        if item.startswith(prefix) and item[len(prefix) :].isdigit()
    ]
    return f"{prefix}{max(numbers, default=0) + 1:03d}"


def build_patient_override(patient: Patient) -> dict[str, float]:
    """Extract non-null personalized threshold overrides for ChainMap."""
    override: dict[str, float] = {}
    if patient.custom_moderate_limit is not None:
        override["moderate_limit"] = patient.custom_moderate_limit
    if patient.custom_high_limit is not None:
        override["high_limit"] = patient.custom_high_limit
    if patient.custom_max_limit is not None:
        override["max_limit"] = patient.custom_max_limit
    return override


def get_patient_or_raise(db: Session, patient_id: str) -> Patient:
    """Fetch a patient by ID or raise ResourceNotFoundError."""
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise ResourceNotFoundError(f"Patient '{patient_id}' not found.")
    return patient


def get_drug_or_raise(db: Session, drug_code: str) -> DrugRule:
    """Fetch a drug rule by normalized code or raise ResourceNotFoundError."""
    normalized = drug_code.strip().upper()
    drug = db.get(DrugRule, normalized)
    if drug is None:
        raise ResourceNotFoundError(f"Drug rule '{normalized}' not found.")
    return drug


def get_latest_measurement(
    db: Session,
    patient_id: str,
) -> BodyMeasurement | None:
    """Return the most recent body measurement record for a patient."""
    stmt = (
        select(BodyMeasurement)
        .where(BodyMeasurement.patient_id == patient_id)
        .order_by(
            BodyMeasurement.measured_date.desc(),
            BodyMeasurement.measurement_id.desc(),
        )
    )
    return db.scalars(stmt).first()
