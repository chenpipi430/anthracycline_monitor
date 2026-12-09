"""Pydantic schemas for API request validation and response serialization."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiskLevel = Literal["SAFE", "MODERATE", "HIGH", "CRITICAL"]


# --- Patient Schemas ---
class PatientCreate(BaseModel):
    """Payload for creating a new patient."""

    patient_id: str = Field(..., min_length=1, examples=["P007"])
    name: str = Field(..., min_length=1, examples=["林小明"])
    age: int = Field(..., gt=0, le=120, examples=[55])
    sex: Literal["M", "F"] = Field(..., examples=["M"])
    custom_moderate_limit: float | None = Field(default=None, gt=0)
    custom_high_limit: float | None = Field(default=None, gt=0)
    custom_max_limit: float | None = Field(default=None, gt=0)
    risk_note: str | None = None


class PatientUpdate(BaseModel):
    """Payload for updating patient age or personalized risk thresholds."""

    age: int | None = Field(default=None, gt=0, le=120)
    custom_moderate_limit: float | None = Field(default=None, gt=0)
    custom_high_limit: float | None = Field(default=None, gt=0)
    custom_max_limit: float | None = Field(default=None, gt=0)
    risk_note: str | None = None


class PatientResponse(BaseModel):
    """Serialized patient record."""

    model_config = ConfigDict(from_attributes=True)

    patient_id: str
    name: str
    age: int
    sex: str
    custom_moderate_limit: float | None
    custom_high_limit: float | None
    custom_max_limit: float | None
    risk_note: str | None


# --- Body Measurement Schemas ---
class MeasurementCreate(BaseModel):
    """Payload for recording a new height/weight measurement."""

    measured_date: date = Field(..., examples=["2026-12-09"])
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


# --- Drug Rule Schemas ---
class DrugRuleCreate(BaseModel):
    """Payload for adding a new anthracycline conversion rule."""

    drug_code: str = Field(..., min_length=1, max_length=16, examples=["EPI"])
    drug_name: str = Field(..., min_length=1, examples=["Epirubicin"])
    equiv_factor: float = Field(..., gt=0, examples=[0.67])
    moderate_limit: float = Field(default=250.0, gt=0)
    high_limit: float = Field(default=400.0, gt=0)
    max_limit: float = Field(default=550.0, gt=0)


class DrugRuleResponse(BaseModel):
    """Serialized drug conversion rule."""

    model_config = ConfigDict(from_attributes=True)

    drug_code: str
    drug_name: str
    equiv_factor: float
    moderate_limit: float
    high_limit: float
    max_limit: float


# --- Administration & Simulation Schemas ---
class DoseSimulationRequest(BaseModel):
    """Payload for pre-order cumulative dose simulation."""

    drug_code: str = Field(..., min_length=1, examples=["DOX"])
    dose_mg: float = Field(..., gt=0, examples=[100.0])
    planned_date: date | None = None


class AdministrationCreate(BaseModel):
    """Payload for committing an actual administration record."""

    drug_code: str = Field(..., min_length=1, examples=["DOX"])
    admin_date: date = Field(..., examples=["2026-12-09"])
    dose_mg: float = Field(..., gt=0, examples=[100.0])
    force_override: bool = False


class AdministrationResponse(BaseModel):
    """Serialized administration record."""

    model_config = ConfigDict(from_attributes=True)

    admin_id: str
    patient_id: str
    drug_code: str
    admin_date: str
    dose_mg: float
    bsa_used: float
    equiv_dose_mg_m2: float


class TimelinePoint(BaseModel):
    """Single chronological administration entry with running cumulative total."""

    admin_id: str
    admin_date: str
    drug_code: str
    drug_name: str
    dose_mg: float
    bsa_used: float
    equiv_dose_mg_m2: float
    cumulative_dose_mg_m2: float


class RiskAssessmentResponse(BaseModel):
    """Clinical risk evaluation result with actionable monitoring advice."""

    cumulative_dose: float
    moderate_limit: float
    high_limit: float
    max_limit: float
    risk_level: RiskLevel
    utilization_pct: float
    remaining_dose: float
    monitoring_recommendation: str


class DoseSimulationResponse(BaseModel):
    """Comparison between current and projected cumulative exposure."""

    patient_id: str
    drug_code: str
    drug_name: str
    planned_dose_mg: float
    bsa_used: float
    planned_equiv_dose_mg_m2: float
    bsa_warning: str | None
    current_assessment: RiskAssessmentResponse
    projected_assessment: RiskAssessmentResponse
    exceeds_max_limit: bool
    profile_summary: str


class PatientSummaryResponse(BaseModel):
    """Comprehensive clinical profile for a single patient."""

    patient: PatientResponse
    latest_measurement: MeasurementResponse | None
    bsa_warning: str | None
    administration_count: int
    assessment: RiskAssessmentResponse
    profile_summary: str
    timeline: list[TimelinePoint]


class DashboardPatientItem(BaseModel):
    """Summary row for a patient on the cohort monitoring dashboard."""

    patient_id: str
    name: str
    age: int
    sex: str
    latest_bsa: float | None
    bsa_warning: str | None
    administration_count: int
    cumulative_dose: float
    moderate_limit: float
    high_limit: float
    max_limit: float
    risk_level: RiskLevel
    utilization_pct: float
    monitoring_recommendation: str
    risk_note: str | None


class DashboardSummaryResponse(BaseModel):
    """Cohort-wide monitoring summary powered by collections.Counter."""

    total_patients: int
    risk_counts: dict[str, int]
    patients: list[DashboardPatientItem]
