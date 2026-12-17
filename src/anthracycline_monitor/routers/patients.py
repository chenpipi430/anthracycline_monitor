"""Patient demographics and BSA measurement endpoints (/api/v1/patients)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from anthracycline_monitor.core.dependencies import (
    DbSession,
    PhysicianUser,
    get_current_user,
)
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
def create_patient(
    payload: PatientCreate,
    _physician: PhysicianUser,
    db: DbSession,
):
    """Register a new patient (physician only)."""
    return patient_service.create_patient(db, payload)


@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: str, db: DbSession):
    """Retrieve a single patient record."""
    return patient_service.get_patient(db, patient_id)


@router.patch("/{patient_id}", response_model=PatientResponse)
def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    physician: PhysicianUser,
    db: DbSession,
):
    """Update patient birth_date or personalized thresholds (physician only)."""
    return patient_service.update_patient(
        db=db,
        patient_id=patient_id,
        payload=payload,
        actor=physician,
    )


@router.delete("/{patient_id}", status_code=204)
def delete_patient(
    patient_id: str,
    physician: PhysicianUser,
    db: DbSession,
) -> None:
    """Delete a patient without administration history (physician only)."""
    patient_service.delete_patient_cascade(db, patient_id, actor=physician)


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
    _physician: PhysicianUser,
    db: DbSession,
):
    """Record height/weight and compute BSA (physician only)."""
    return patient_service.create_measurement(db, patient_id, payload)
