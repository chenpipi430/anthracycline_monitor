"""Pydantic schemas for patient demographics and BSA measurements."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PatientCreate(BaseModel):
    """Payload for creating a new patient."""

    patient_id: str = Field(..., min_length=1, examples=["P007"])
    name: str = Field(..., min_length=1, examples=["林小明"])
    birth_date: date = Field(..., examples=["1971-05-20"])
    sex: Literal["M", "F"] = Field(..., examples=["M"])
    custom_moderate_limit: float | None = Field(default=None, gt=0)
    custom_high_limit: float | None = Field(default=None, gt=0)
    custom_max_limit: float | None = Field(default=None, gt=0)
    risk_note: str | None = None


class PatientUpdate(BaseModel):
    """Payload for updating patient birth_date or personalized risk thresholds."""

    birth_date: date | None = None
    custom_moderate_limit: float | None = Field(default=None, gt=0)
    custom_high_limit: float | None = Field(default=None, gt=0)
    custom_max_limit: float | None = Field(default=None, gt=0)
    risk_note: str | None = None


class PatientResponse(BaseModel):
    """Serialized patient record with dynamically computed age."""

    model_config = ConfigDict(from_attributes=True)

    patient_id: str
    name: str
    birth_date: str
    age: int
    sex: str
    custom_moderate_limit: float | None
    custom_high_limit: float | None
    custom_max_limit: float | None
    risk_note: str | None


class MeasurementCreate(BaseModel):
    """Payload for recording a new height/weight measurement."""

    measured_date: date = Field(..., examples=["2026-12-10"])
    height_cm: float = Field(..., gt=0, le=250, examples=[168.0])
    weight_kg: float = Field(..., gt=0, le=300, examples=[65.0])
    formula: Literal["Mosteller", "DuBois"] = "Mosteller"


class MeasurementResponse(BaseModel):
    """Serialized body measurement with calculated BSA."""

    model_config = ConfigDict(from_attributes=True)

    measurement_id: str
    patient_id: str
    measured_date: str
    height_cm: float
    weight_kg: float
    bsa: float
    formula_used: str
