"""Application service layer bridging SQLAlchemy ORM and the clinical domain."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.domain import (
    BaseBSACalculator,
    CumulativeDoseProfile,
    DoseLimitExceededError,
    DoseRecord,
    DuBoisCalculator,
    DuplicateResourceError,
    InvalidClinicalValueError,
    MissingBSAError,
    MostellerCalculator,
    ResourceNotFoundError,
    calculate_equivalent_dose,
    check_bsa_freshness,
    evaluate_risk,
    group_doses_by_patient,
    resolve_risk_thresholds,
    summarize_risk_distribution,
)
from anthracycline_monitor.models import (
    Administration,
    BodyMeasurement,
    DrugRule,
    Patient,
)
from anthracycline_monitor.schemas import (
    AdministrationCreate,
    DoseSimulationRequest,
    DrugRuleCreate,
    MeasurementCreate,
    PatientCreate,
    PatientUpdate,
)

BSA_CALCULATORS: dict[str, BaseBSACalculator] = {
    "Mosteller": MostellerCalculator(),
    "DuBois": DuBoisCalculator(),
}


def _generate_next_id(existing_ids: list[str], prefix: str) -> str:
    """Generate the next sequential string identifier (e.g., M001, A001)."""
    numbers = [
        int(item[len(prefix) :])
        for item in existing_ids
        if item.startswith(prefix) and item[len(prefix) :].isdigit()
    ]
    return f"{prefix}{max(numbers, default=0) + 1:03d}"


def _build_patient_override(patient: Patient) -> dict[str, float]:
    """Extract non-null personalized threshold overrides for ChainMap."""
    override: dict[str, float] = {}
    if patient.custom_moderate_limit is not None:
        override["moderate_limit"] = patient.custom_moderate_limit
    if patient.custom_high_limit is not None:
        override["high_limit"] = patient.custom_high_limit
    if patient.custom_max_limit is not None:
        override["max_limit"] = patient.custom_max_limit
    return override


def _get_patient_or_raise(db: Session, patient_id: str) -> Patient:
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise ResourceNotFoundError(f"Patient '{patient_id}' not found.")
    return patient


def _get_drug_or_raise(db: Session, drug_code: str) -> DrugRule:
    normalized = drug_code.strip().upper()
    drug = db.get(DrugRule, normalized)
    if drug is None:
        raise ResourceNotFoundError(f"Drug rule '{normalized}' not found.")
    return drug


def _get_latest_measurement(
    db: Session,
    patient_id: str,
) -> BodyMeasurement | None:
    stmt = (
        select(BodyMeasurement)
        .where(BodyMeasurement.patient_id == patient_id)
        .order_by(
            BodyMeasurement.measured_date.desc(),
            BodyMeasurement.measurement_id.desc(),
        )
    )
    return db.scalars(stmt).first()


def _build_dose_profile(
    db: Session,
    patient_id: str,
) -> tuple[CumulativeDoseProfile, list[tuple[Administration, str]]]:
    """Load patient administrations and build a domain CumulativeDoseProfile."""
    stmt = (
        select(Administration, DrugRule.drug_name)
        .join(DrugRule, Administration.drug_code == DrugRule.drug_code)
        .where(Administration.patient_id == patient_id)
        .order_by(Administration.admin_date.asc(), Administration.admin_id.asc())
    )
    rows = [(row[0], row[1]) for row in db.execute(stmt).all()]
    records = [
        DoseRecord(
            admin_date=admin.admin_date,
            drug_name=drug_name,
            dose_mg=admin.dose_mg,
            bsa_used=admin.bsa_used,
            equiv_dose_mg_m2=admin.equiv_dose_mg_m2,
        )
        for admin, drug_name in rows
    ]
    return CumulativeDoseProfile(patient_id=patient_id, records=records), rows


# ==========================================
# Drug Rule Services
# ==========================================
def list_drug_rules(db: Session) -> list[DrugRule]:
    """Return all configured anthracycline drug rules."""
    stmt = select(DrugRule).order_by(DrugRule.drug_code)
    return list(db.scalars(stmt).all())


def create_drug_rule(db: Session, payload: DrugRuleCreate) -> DrugRule:
    """Create a new drug conversion rule after validating thresholds."""
    code = payload.drug_code.strip().upper()
    if db.get(DrugRule, code) is not None:
        raise DuplicateResourceError(f"Drug code '{code}' already exists.")

    resolve_risk_thresholds(
        hospital_policy={
            "moderate_limit": payload.moderate_limit,
            "high_limit": payload.high_limit,
            "max_limit": payload.max_limit,
        }
    )

    rule = DrugRule(
        drug_code=code,
        drug_name=payload.drug_name.strip(),
        equiv_factor=payload.equiv_factor,
        moderate_limit=payload.moderate_limit,
        high_limit=payload.high_limit,
        max_limit=payload.max_limit,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


# ==========================================
# Patient CRUD & Cascade Delete Services
# ==========================================
def list_patients(
    db: Session,
    sex: str | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
) -> list[Patient]:
    """Query patients with optional sex and age filters."""
    if min_age is not None and max_age is not None and min_age > max_age:
        raise InvalidClinicalValueError("min_age cannot be greater than max_age.")

    stmt = select(Patient)
    if sex is not None:
        stmt = stmt.where(Patient.sex == sex)
    if min_age is not None:
        stmt = stmt.where(Patient.age >= min_age)
    if max_age is not None:
        stmt = stmt.where(Patient.age <= max_age)

    stmt = stmt.order_by(Patient.patient_id)
    return list(db.scalars(stmt).all())


def get_patient(db: Session, patient_id: str) -> Patient:
    """Retrieve a single patient by ID."""
    return _get_patient_or_raise(db, patient_id)


def create_patient(db: Session, payload: PatientCreate) -> Patient:
    """Create a new patient and validate any personalized threshold overrides."""
    clean_id = payload.patient_id.strip()
    if db.get(Patient, clean_id) is not None:
        raise DuplicateResourceError(f"Patient '{clean_id}' already exists.")

    override: dict[str, float] = {}
    if payload.custom_moderate_limit is not None:
        override["moderate_limit"] = payload.custom_moderate_limit
    if payload.custom_high_limit is not None:
        override["high_limit"] = payload.custom_high_limit
    if payload.custom_max_limit is not None:
        override["max_limit"] = payload.custom_max_limit

    resolve_risk_thresholds(patient_override=override, patient_age=payload.age)

    patient = Patient(
        patient_id=clean_id,
        name=payload.name.strip(),
        age=payload.age,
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
) -> Patient:
    """Update patient age and/or personalized risk limits."""
    patient = _get_patient_or_raise(db, patient_id)
    update_data = payload.model_dump(exclude_unset=True)

    if "age" in update_data and update_data["age"] is not None:
        patient.age = update_data["age"]
    if "custom_moderate_limit" in update_data:
        patient.custom_moderate_limit = update_data["custom_moderate_limit"]
    if "custom_high_limit" in update_data:
        patient.custom_high_limit = update_data["custom_high_limit"]
    if "custom_max_limit" in update_data:
        patient.custom_max_limit = update_data["custom_max_limit"]
    if "risk_note" in update_data:
        patient.risk_note = update_data["risk_note"]

    resolve_risk_thresholds(
        patient_override=_build_patient_override(patient),
        patient_age=patient.age,
    )

    db.commit()
    db.refresh(patient)
    return patient


def delete_patient_cascade(db: Session, patient_id: str) -> None:
    """Delete a patient along with all administrations and body measurements."""
    patient = _get_patient_or_raise(db, patient_id)

    admins = db.scalars(
        select(Administration).where(Administration.patient_id == patient_id)
    ).all()
    for admin in admins:
        db.delete(admin)

    measurements = db.scalars(
        select(BodyMeasurement).where(BodyMeasurement.patient_id == patient_id)
    ).all()
    for measurement in measurements:
        db.delete(measurement)

    db.delete(patient)
    db.commit()


# ==========================================
# Body Measurement Services (ABC Calculators)
# ==========================================
def list_measurements(db: Session, patient_id: str) -> list[BodyMeasurement]:
    """List body measurements for a patient in reverse chronological order."""
    _get_patient_or_raise(db, patient_id)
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
    """Record a height/weight entry and compute BSA using the selected ABC formula."""
    _get_patient_or_raise(db, patient_id)
    calculator = BSA_CALCULATORS[payload.formula]
    bsa = calculator.calculate(
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
    )

    existing_ids = list(db.scalars(select(BodyMeasurement.measurement_id)).all())
    measurement_id = _generate_next_id(existing_ids, "M")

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


# ==========================================
# Clinical Summary, Simulation & Administration
# ==========================================
def get_patient_summary(
    db: Session,
    patient_id: str,
    reference_date: date | None = None,
) -> dict:
    """Return full cumulative profile, risk level, BSA freshness, and timeline."""
    patient = _get_patient_or_raise(db, patient_id)
    ref_date = reference_date or date.today()

    latest = _get_latest_measurement(db, patient_id)
    bsa_warning = (
        check_bsa_freshness(
            measured_date=date.fromisoformat(latest.measured_date),
            reference_date=ref_date,
        )
        if latest is not None
        else "尚未登錄身高體重紀錄，無法進行新處方劑量計算。"
    )

    profile, rows = _build_dose_profile(db, patient_id)
    thresholds = resolve_risk_thresholds(
        patient_override=_build_patient_override(patient),
        patient_age=patient.age,
    )
    assessment = evaluate_risk(profile.total_equiv_dose, thresholds=thresholds)

    timeline: list[dict] = []
    running_total = 0.0
    for admin, drug_name in rows:
        running_total = round(running_total + admin.equiv_dose_mg_m2, 2)
        timeline.append(
            {
                "admin_id": admin.admin_id,
                "admin_date": admin.admin_date,
                "drug_code": admin.drug_code,
                "drug_name": drug_name,
                "dose_mg": admin.dose_mg,
                "bsa_used": admin.bsa_used,
                "equiv_dose_mg_m2": admin.equiv_dose_mg_m2,
                "cumulative_dose_mg_m2": running_total,
            }
        )

    return {
        "patient": patient,
        "latest_measurement": latest,
        "bsa_warning": bsa_warning,
        "administration_count": len(profile),
        "assessment": assessment,
        "profile_summary": str(profile),
        "timeline": timeline,
    }


def simulate_planned_dose(
    db: Session,
    patient_id: str,
    payload: DoseSimulationRequest,
) -> dict:
    """Simulate a planned administration without writing to the database."""
    patient = _get_patient_or_raise(db, patient_id)
    drug = _get_drug_or_raise(db, payload.drug_code)
    latest = _get_latest_measurement(db, patient_id)
    if latest is None:
        raise MissingBSAError(
            f"Patient '{patient_id}' has no BSA measurement. "
            "Please record height and weight first."
        )

    planned_date = payload.planned_date or date.today()
    bsa_warning = check_bsa_freshness(
        measured_date=date.fromisoformat(latest.measured_date),
        reference_date=planned_date,
    )

    equiv_dose = calculate_equivalent_dose(
        dose_mg=payload.dose_mg,
        bsa=latest.bsa,
        equiv_factor=drug.equiv_factor,
    )

    current_profile, _ = _build_dose_profile(db, patient_id)
    planned_record = DoseRecord(
        admin_date=planned_date.isoformat(),
        drug_name=drug.drug_name,
        dose_mg=payload.dose_mg,
        bsa_used=latest.bsa,
        equiv_dose_mg_m2=equiv_dose,
    )
    projected_profile = current_profile + planned_record

    thresholds = resolve_risk_thresholds(
        patient_override=_build_patient_override(patient),
        patient_age=patient.age,
        hospital_policy={
            "moderate_limit": drug.moderate_limit,
            "high_limit": drug.high_limit,
            "max_limit": drug.max_limit,
        },
    )
    current_eval = evaluate_risk(
        current_profile.total_equiv_dose,
        thresholds=thresholds,
    )
    projected_eval = evaluate_risk(
        projected_profile.total_equiv_dose,
        thresholds=thresholds,
    )

    return {
        "patient_id": patient_id,
        "drug_code": drug.drug_code,
        "drug_name": drug.drug_name,
        "planned_dose_mg": payload.dose_mg,
        "bsa_used": latest.bsa,
        "planned_equiv_dose_mg_m2": equiv_dose,
        "bsa_warning": bsa_warning,
        "current_assessment": current_eval,
        "projected_assessment": projected_eval,
        "exceeds_max_limit": projected_eval["risk_level"] == "CRITICAL",
        "profile_summary": str(projected_profile),
    }


def create_administration(
    db: Session,
    patient_id: str,
    payload: AdministrationCreate,
) -> Administration:
    """Persist an administration record after enforcing cumulative dose limits."""
    sim = simulate_planned_dose(
        db=db,
        patient_id=patient_id,
        payload=DoseSimulationRequest(
            drug_code=payload.drug_code,
            dose_mg=payload.dose_mg,
            planned_date=payload.admin_date,
        ),
    )

    if sim["exceeds_max_limit"] and not payload.force_override:
        projected = sim["projected_assessment"]
        raise DoseLimitExceededError(
            f"Projected cumulative dose ({projected['cumulative_dose']} mg/m^2) "
            f"reaches or exceeds limit ({projected['max_limit']} mg/m^2). "
            "Set force_override=True after clinical review to proceed."
        )

    existing_ids = list(db.scalars(select(Administration.admin_id)).all())
    admin_id = _generate_next_id(existing_ids, "A")

    admin = Administration(
        admin_id=admin_id,
        patient_id=patient_id,
        drug_code=sim["drug_code"],
        admin_date=payload.admin_date.isoformat(),
        dose_mg=payload.dose_mg,
        bsa_used=sim["bsa_used"],
        equiv_dose_mg_m2=sim["planned_equiv_dose_mg_m2"],
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


# ==========================================
# Cohort Dashboard Service (Counter + defaultdict)
# ==========================================
def get_dashboard_summary(
    db: Session,
    risk_level: str | None = None,
    reference_date: date | None = None,
) -> dict:
    """Aggregate cohort-wide risk metrics using defaultdict and Counter."""
    ref_date = reference_date or date.today()
    patients = list(db.scalars(select(Patient).order_by(Patient.patient_id)).all())

    admin_rows = db.execute(
        select(Administration, DrugRule.drug_name).join(
            DrugRule, Administration.drug_code == DrugRule.drug_code
        )
    ).all()
    grouped_doses = group_doses_by_patient(
        [
            (
                admin.patient_id,
                DoseRecord(
                    admin_date=admin.admin_date,
                    drug_name=drug_name,
                    dose_mg=admin.dose_mg,
                    bsa_used=admin.bsa_used,
                    equiv_dose_mg_m2=admin.equiv_dose_mg_m2,
                ),
            )
            for admin, drug_name in admin_rows
        ]
    )

    all_items: list[dict] = []
    all_risk_levels: list[str] = []

    for patient in patients:
        records = grouped_doses.get(patient.patient_id, [])
        profile = CumulativeDoseProfile(patient_id=patient.patient_id, records=records)
        thresholds = resolve_risk_thresholds(
            patient_override=_build_patient_override(patient),
            patient_age=patient.age,
        )
        assessment = evaluate_risk(profile.total_equiv_dose, thresholds=thresholds)
        all_risk_levels.append(str(assessment["risk_level"]))

        latest = _get_latest_measurement(db, patient.patient_id)
        bsa_warning = (
            check_bsa_freshness(
                measured_date=date.fromisoformat(latest.measured_date),
                reference_date=ref_date,
            )
            if latest is not None
            else "尚無體位紀錄"
        )

        all_items.append(
            {
                "patient_id": patient.patient_id,
                "name": patient.name,
                "age": patient.age,
                "sex": patient.sex,
                "latest_bsa": latest.bsa if latest is not None else None,
                "bsa_warning": bsa_warning,
                "administration_count": len(profile),
                "cumulative_dose": assessment["cumulative_dose"],
                "moderate_limit": assessment["moderate_limit"],
                "high_limit": assessment["high_limit"],
                "max_limit": assessment["max_limit"],
                "risk_level": assessment["risk_level"],
                "utilization_pct": assessment["utilization_pct"],
                "monitoring_recommendation": assessment["monitoring_recommendation"],
                "risk_note": patient.risk_note,
            }
        )

    risk_counts = summarize_risk_distribution(all_risk_levels)
    filtered_items = (
        [item for item in all_items if item["risk_level"] == risk_level]
        if risk_level is not None
        else all_items
    )

    return {
        "total_patients": len(patients),
        "risk_counts": risk_counts,
        "patients": filtered_items,
    }
