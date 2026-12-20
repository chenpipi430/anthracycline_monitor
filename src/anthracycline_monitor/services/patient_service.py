"""Application service for patient CRUD and BSA body measurements."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.domain import (
    BaseBSACalculator,
    ClinicalConflictError,
    DuBoisCalculator,
    DuplicateResourceError,
    InvalidClinicalValueError,
    MostellerCalculator,
    calculate_age,
    resolve_risk_thresholds,
)
from anthracycline_monitor.models import (
    Administration,
    BodyMeasurement,
    Patient,
    UserAccount,
)
from anthracycline_monitor.schemas import (
    MeasurementCreate,
    PatientCreate,
    PatientUpdate,
)
from anthracycline_monitor.services import audit_service
from anthracycline_monitor.services.common import (
    build_patient_override,
    generate_next_id,
    get_patient_or_raise,
)

BSA_CALCULATORS: dict[str, BaseBSACalculator] = {
    "Mosteller": MostellerCalculator(),
    "DuBois": DuBoisCalculator(),
}


def list_patients(
    db: Session,
    sex: str | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
) -> list[Patient]:
    """Query patients with optional sex and dynamically computed age filters."""
    if min_age is not None and max_age is not None and min_age > max_age:
        raise InvalidClinicalValueError("min_age cannot be greater than max_age.")

    stmt = select(Patient)
    if sex is not None:
        stmt = stmt.where(Patient.sex == sex)

    stmt = stmt.order_by(Patient.patient_id)
    patients = list(db.scalars(stmt).all())

    if min_age is not None:
        patients = [p for p in patients if p.age >= min_age]
    if max_age is not None:
        patients = [p for p in patients if p.age <= max_age]
    return patients


def get_patient(db: Session, patient_id: str) -> Patient:
    """Retrieve a single patient by ID."""
    return get_patient_or_raise(db, patient_id)


def create_patient(db: Session, payload: PatientCreate) -> Patient:
    """Create a new patient and validate any personalized threshold overrides."""
    clean_id = payload.patient_id.strip()
    if db.get(Patient, clean_id) is not None:
        raise DuplicateResourceError(f"Patient '{clean_id}' already exists.")

    computed_age = calculate_age(payload.birth_date)

    override: dict[str, float] = {}
    if payload.custom_moderate_limit is not None:
        override["moderate_limit"] = payload.custom_moderate_limit
    if payload.custom_high_limit is not None:
        override["high_limit"] = payload.custom_high_limit
    if payload.custom_max_limit is not None:
        override["max_limit"] = payload.custom_max_limit

    resolve_risk_thresholds(patient_override=override, patient_age=computed_age)

    patient = Patient(
        patient_id=clean_id,
        name=payload.name.strip(),
        birth_date=payload.birth_date.isoformat(),
        sex=payload.sex,
        custom_moderate_limit=payload.custom_moderate_limit,
        custom_high_limit=payload.custom_high_limit,
        custom_max_limit=payload.custom_max_limit,
        risk_note=payload.risk_note,
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def update_patient(
    db: Session,
    patient_id: str,
    payload: PatientUpdate,
    actor: UserAccount,
) -> Patient:
    """Update patient birth_date or personalized limits with audit logging."""
    patient = get_patient_or_raise(db, patient_id)
    old_limits = (
        patient.custom_moderate_limit,
        patient.custom_high_limit,
        patient.custom_max_limit,
    )
    update_data = payload.model_dump(exclude_unset=True)

    if "birth_date" in update_data and update_data["birth_date"] is not None:
        calculate_age(update_data["birth_date"])
        patient.birth_date = update_data["birth_date"].isoformat()
    if "custom_moderate_limit" in update_data:
        patient.custom_moderate_limit = update_data["custom_moderate_limit"]
    if "custom_high_limit" in update_data:
        patient.custom_high_limit = update_data["custom_high_limit"]
    if "custom_max_limit" in update_data:
        patient.custom_max_limit = update_data["custom_max_limit"]
    if "risk_note" in update_data:
        patient.risk_note = update_data["risk_note"]

    resolve_risk_thresholds(
        patient_override=build_patient_override(patient),
        patient_age=patient.age,
    )

    new_limits = (
        patient.custom_moderate_limit,
        patient.custom_high_limit,
        patient.custom_max_limit,
    )
    if new_limits != old_limits:
        audit_service.record_audit(
            db,
            actor=actor,
            action="PATIENT_LIMIT_UPDATED",
            target_type="PATIENT",
            target_id=patient.patient_id,
            detail=(f"更新個人化門檻 (中/高/上限)：{old_limits} -> {new_limits}"),
        )

    db.commit()
    db.refresh(patient)
    return patient


def delete_patient_cascade(
    db: Session,
    patient_id: str,
    actor: UserAccount,
) -> None:
    """Delete an unused patient record; block deletion if administrations exist."""
    patient = get_patient_or_raise(db, patient_id)

    has_admin = db.scalars(
        select(Administration.admin_id)
        .where(Administration.patient_id == patient_id)
        .limit(1)
    ).first()
    if has_admin is not None:
        raise ClinicalConflictError(
            f"病患 '{patient_id}' 已有歷史給藥紀錄，依病歷保存原則禁止刪除。"
        )

    measurements = db.scalars(
        select(BodyMeasurement).where(BodyMeasurement.patient_id == patient_id)
    ).all()
    for measurement in measurements:
        db.delete(measurement)

    patient_name = patient.name
    db.delete(patient)
    audit_service.record_audit(
        db,
        actor=actor,
        action="PATIENT_DELETED",
        target_type="PATIENT",
        target_id=patient_id,
        detail=f"刪除尚無給藥史之病患檔案（{patient_name}）及其體位紀錄",
    )
    db.commit()


def list_measurements(db: Session, patient_id: str) -> list[BodyMeasurement]:
    """List body measurements for a patient in reverse chronological order."""
    get_patient_or_raise(db, patient_id)
    stmt = (
        select(BodyMeasurement)
        .where(BodyMeasurement.patient_id == patient_id)
        .order_by(
            BodyMeasurement.measured_date.desc(),
            BodyMeasurement.measurement_id.desc(),
        )
    )
    return list(db.scalars(stmt).all())


def create_measurement(
    db: Session,
    patient_id: str,
    payload: MeasurementCreate,
) -> BodyMeasurement:
    """Record height/weight and compute BSA using the selected ABC formula."""
    get_patient_or_raise(db, patient_id)
    calculator = BSA_CALCULATORS[payload.formula]
    bsa = calculator.calculate(
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
    )

    existing_ids = list(db.scalars(select(BodyMeasurement.measurement_id)).all())
    measurement_id = generate_next_id(existing_ids, "M")

    measurement = BodyMeasurement(
        measurement_id=measurement_id,
        patient_id=patient_id,
        measured_date=payload.measured_date.isoformat(),
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        bsa=bsa,
        formula_used=payload.formula,
    )
    db.add(measurement)
    db.commit()
    db.refresh(measurement)
    return measurement
