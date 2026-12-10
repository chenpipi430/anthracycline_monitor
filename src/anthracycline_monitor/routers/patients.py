"""Patient demographics and BSA measurement endpoints (/api/v1/patients)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from anthracycline_monitor.core.dependencies import DbSession, get_current_user
from anthracycline_monitor.schemas import (
    MeasurementCreate,
    MeasurementResponse,
    PatientCreate,
    PatientResponse,
    PatientUpdate,
)
from anthracycline_monitor.services import patient_service

router = APIRouter(
    prefix="/patients",
    tags=["Patients & BSA"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[PatientResponse])
def list_patients(
    db: DbSession,
    sex: Annotated[Literal["M", "F"] | None, Query()] = None,
    min_age: Annotated[int | None, Query(gt=0, le=120)] = None,
    max_age: Annotated[int | None, Query(gt=0, le=120)] = None,
):
    """Query patients with optional demographic filters."""
    return patient_service.list_patients(
        db=db,
        sex=sex,
        min_age=min_age,
        max_age=max_age,
    )


@router.post("", response_model=PatientResponse, status_code=201)
def create_patient(payload: PatientCreate, db: DbSession):
    """Register a new patient."""
    return patient_service.create_patient(db, payload)


@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: str, db: DbSession):
    """Retrieve a single patient record."""
    return patient_service.get_patient(db, patient_id)


@router.patch("/{patient_id}", response_model=PatientResponse)
def update_patient(patient_id: str, payload: PatientUpdate, db: DbSession):
    """Update patient age or personalized threshold overrides."""
    return patient_service.update_patient(db, patient_id, payload)


@router.delete("/{patient_id}", status_code=204)
def delete_patient(patient_id: str, db: DbSession) -> None:
    """Cascade-delete a patient and all associated clinical records."""
    patient_service.delete_patient_cascade(db, patient_id)


@router.get(
    "/{patient_id}/measurements",
    response_model=list[MeasurementResponse],
)
def list_measurements(patient_id: str, db: DbSession):
    """List body measurements for a patient."""
    return patient_service.list_measurements(db, patient_id)


@router.post(
    "/{patient_id}/measurements",
    response_model=MeasurementResponse,
    status_code=201,
)
def create_measurement(
    patient_id: str,
    payload: MeasurementCreate,
    db: DbSession,
):
    """Record height/weight and compute BSA via Mosteller or DuBois."""
    return patient_service.create_measurement(db, patient_id, payload)
