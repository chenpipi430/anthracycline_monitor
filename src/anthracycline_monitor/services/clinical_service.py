"""Application service for risk evaluation, dose simulation, and dashboard."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.domain import (
    CumulativeDoseProfile,
    DoseLimitExceededError,
    DoseRecord,
    MissingBSAError,
    calculate_equivalent_dose,
    check_bsa_freshness,
    evaluate_risk,
    group_doses_by_patient,
    resolve_risk_thresholds,
    summarize_risk_distribution,
)
from anthracycline_monitor.models import Administration, DrugRule, Patient
from anthracycline_monitor.schemas import (
    AdministrationCreate,
    DoseSimulationRequest,
)
from anthracycline_monitor.services.common import (
    build_patient_override,
    generate_next_id,
    get_drug_or_raise,
    get_latest_measurement,
    get_patient_or_raise,
)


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


def get_patient_summary(
    db: Session,
    patient_id: str,
    reference_date: date | None = None,
) -> dict:
    """Return full cumulative profile, risk level, BSA freshness, and timeline."""
    patient = get_patient_or_raise(db, patient_id)
    ref_date = reference_date or date.today()

    latest = get_latest_measurement(db, patient_id)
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
        patient_override=build_patient_override(patient),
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
    patient = get_patient_or_raise(db, patient_id)
    drug = get_drug_or_raise(db, payload.drug_code)
    latest = get_latest_measurement(db, patient_id)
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
        patient_override=build_patient_override(patient),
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
    """Persist an administration record after enforcing cumulative limits."""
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
    admin_id = generate_next_id(existing_ids, "A")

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
        profile = CumulativeDoseProfile(
            patient_id=patient.patient_id,
            records=records,
        )
        thresholds = resolve_risk_thresholds(
            patient_override=build_patient_override(patient),
            patient_age=patient.age,
        )
        assessment = evaluate_risk(profile.total_equiv_dose, thresholds=thresholds)
        all_risk_levels.append(str(assessment["risk_level"]))

        latest = get_latest_measurement(db, patient.patient_id)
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
