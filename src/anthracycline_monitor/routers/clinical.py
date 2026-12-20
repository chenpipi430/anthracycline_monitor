"""Clinical evaluation, dose simulation, administration, and dashboard API."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from anthracycline_monitor.core.dependencies import (
    DbSession,
    PhysicianUser,
    get_current_user,
)
from anthracycline_monitor.schemas import (
    AdministrationCreate,
    AdministrationResponse,
    AdministrationVoidRequest,
    DashboardSummaryResponse,
    DoseSimulationRequest,
    DoseSimulationResponse,
    PatientSummaryResponse,
    RiskLevel,
)
from anthracycline_monitor.services import clinical_service

router = APIRouter(
    tags=["Clinical Monitoring"],
    dependencies=[Depends(get_current_user)],
)


@router.get(
    "/patients/{patient_id}/summary",
    response_model=PatientSummaryResponse,
)
def get_patient_summary(patient_id: str, db: DbSession):
    """Return cumulative dose timeline, BSA freshness, and risk assessment."""
    return clinical_service.get_patient_summary(db, patient_id)


@router.post(
    "/patients/{patient_id}/simulate-dose",
    response_model=DoseSimulationResponse,
)
def simulate_dose(
    patient_id: str,
    payload: DoseSimulationRequest,
    db: DbSession,
):
    """Non-destructively preview cumulative risk for a planned dose."""
    return clinical_service.simulate_planned_dose(db, patient_id, payload)


@router.post(
    "/patients/{patient_id}/administrations",
    response_model=AdministrationResponse,
    status_code=201,
)
def create_administration(
    patient_id: str,
    payload: AdministrationCreate,
    physician: PhysicianUser,
    db: DbSession,
):
    """Persist an administration record with backdate, duplicate, and 409 guards."""
    return clinical_service.create_administration(
        db=db,
        patient_id=patient_id,
        payload=payload,
        actor=physician,
    )


@router.post(
    "/patients/{patient_id}/administrations/{admin_id}/void",
    response_model=AdministrationResponse,
)
def void_administration(
    patient_id: str,
    admin_id: str,
    payload: AdministrationVoidRequest,
    physician: PhysicianUser,
    db: DbSession,
):
    """Soft-void an erroneous or cancelled administration record."""
    return clinical_service.void_administration(
        db=db,
        patient_id=patient_id,
        admin_id=admin_id,
        reason=payload.reason,
        actor=physician,
    )


@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: DbSession,
    risk_level: Annotated[RiskLevel | None, Query()] = None,
):
    """Aggregate cohort-wide risk distribution and patient summaries."""
    return clinical_service.get_dashboard_summary(db, risk_level=risk_level)
