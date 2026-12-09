"""FastAPI router mapping clinical endpoints and custom exceptions to HTTP."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from anthracycline_monitor.database import get_db
from anthracycline_monitor.domain import (
    DoseLimitExceededError,
    DuplicateResourceError,
    InvalidClinicalValueError,
    MissingBSAError,
    ResourceNotFoundError,
)
from anthracycline_monitor.schemas import (
    AdministrationCreate,
    AdministrationResponse,
    DashboardSummaryResponse,
    DoseSimulationRequest,
    DoseSimulationResponse,
    DrugRuleCreate,
    DrugRuleResponse,
    MeasurementCreate,
    MeasurementResponse,
    PatientCreate,
    PatientResponse,
    PatientSummaryResponse,
    PatientUpdate,
)
from anthracycline_monitor.services import monitor_service

router = APIRouter()
DbSession = Annotated[Session, Depends(get_db)]


# ==========================================
# Dashboard & Drug Rules
# ==========================================
@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    db: DbSession,
    risk_level: Literal["SAFE", "WARNING", "HIGH"] | None = None,
):
    """Return cohort risk distribution and patient monitoring table."""
    return monitor_service.get_dashboard_summary(db, risk_level=risk_level)


@router.get("/drugs", response_model=list[DrugRuleResponse])
def list_drug_rules(db: DbSession):
    """List all anthracycline conversion rules."""
    return monitor_service.list_drug_rules(db)


@router.post(
    "/drugs",
    response_model=DrugRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_drug_rule(payload: DrugRuleCreate, db: DbSession):
    """Add a new anthracycline drug rule."""
    try:
        return monitor_service.create_drug_rule(db, payload)
    except DuplicateResourceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidClinicalValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==========================================
# Patients CRUD
# ==========================================
@router.get("/patients", response_model=list[PatientResponse])
def list_patients(
    db: DbSession,
    sex: Literal["M", "F"] | None = None,
    min_age: Annotated[int | None, Query(gt=0)] = None,
    max_age: Annotated[int | None, Query(gt=0)] = None,
):
    """List patients with optional sex and age range filters."""
    try:
        return monitor_service.list_patients(
            db,
            sex=sex,
            min_age=min_age,
            max_age=max_age,
        )
    except InvalidClinicalValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/patients",
    response_model=PatientResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_patient(payload: PatientCreate, db: DbSession):
    """Create a new patient record."""
    try:
        return monitor_service.create_patient(db, payload)
    except DuplicateResourceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidClinicalValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/patients/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: str, db: DbSession):
    """Retrieve a single patient's basic demographics."""
    try:
        return monitor_service.get_patient(db, patient_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/patients/{patient_id}", response_model=PatientResponse)
def update_patient(patient_id: str, payload: PatientUpdate, db: DbSession):
    """Update a patient's age or personalized cumulative dose thresholds."""
    try:
        return monitor_service.update_patient(db, patient_id, payload)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidClinicalValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/patients/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_patient(patient_id: str, db: DbSession):
    """Delete a patient and cascade-delete measurements and administrations."""
    try:
        monitor_service.delete_patient_cascade(db, patient_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ==========================================
# Body Measurements (BSA)
# ==========================================
@router.get(
    "/patients/{patient_id}/measurements",
    response_model=list[MeasurementResponse],
)
def list_measurements(patient_id: str, db: DbSession):
    """List body measurements for a patient."""
    try:
        return monitor_service.list_measurements(db, patient_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/patients/{patient_id}/measurements",
    response_model=MeasurementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_measurement(
    patient_id: str,
    payload: MeasurementCreate,
    db: DbSession,
):
    """Add a height/weight measurement and calculate BSA automatically."""
    try:
        return monitor_service.create_measurement(db, patient_id, payload)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidClinicalValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==========================================
# Clinical Summary, Simulation & Administration
# ==========================================
@router.get("/patients/{patient_id}/summary", response_model=PatientSummaryResponse)
def get_patient_summary(patient_id: str, db: DbSession):
    """Get cumulative dose profile, risk evaluation, and timeline for plotting."""
    try:
        return monitor_service.get_patient_summary(db, patient_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/patients/{patient_id}/simulate", response_model=DoseSimulationResponse)
def simulate_planned_dose(
    patient_id: str,
    payload: DoseSimulationRequest,
    db: DbSession,
):
    """Run a non-destructive pre-order simulation before committing a dose."""
    try:
        return monitor_service.simulate_planned_dose(db, patient_id, payload)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (MissingBSAError, InvalidClinicalValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/patients/{patient_id}/administrations",
    response_model=AdministrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_administration(
    patient_id: str,
    payload: AdministrationCreate,
    db: DbSession,
):
    """Record a chemotherapy administration with cumulative limit protection."""
    try:
        return monitor_service.create_administration(db, patient_id, payload)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (MissingBSAError, InvalidClinicalValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DoseLimitExceededError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc