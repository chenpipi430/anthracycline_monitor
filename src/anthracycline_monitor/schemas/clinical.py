"""Pydantic schemas for clinical risk evaluation, simulation, and dashboard."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from anthracycline_monitor.schemas.patient import (
    MeasurementResponse,
    PatientResponse,
)

RiskLevel = Literal["SAFE", "MODERATE", "HIGH", "CRITICAL"]


class DoseSimulationRequest(BaseModel):
    """Payload for pre-order cumulative dose simulation."""

    drug_code: str = Field(..., min_length=1, examples=["DOX"])
    dose_mg: float = Field(..., gt=0, examples=[100.0])
    planned_date: date | None = None


class AdministrationCreate(BaseModel):
    """Payload for committing an actual administration record."""

    drug_code: str = Field(..., min_length=1, examples=["DOX"])
    admin_date: date = Field(..., examples=["2026-12-15"])
    dose_mg: float = Field(..., gt=0, examples=[100.0])
    force_override: bool = False
    override_reason: str | None = Field(
        default=None,
        examples=["LVEF 正常且已併用 Dexrazoxane，經主治醫師評估繼續療程"],
    )


class AdministrationVoidRequest(BaseModel):
    """Payload for voiding an existing administration record with a reason."""

    reason: str = Field(..., min_length=2, examples=["病患當日發燒取消化療"])


class AdministrationResponse(BaseModel):
    """Serialized administration record with override and void audit metadata."""

    model_config = ConfigDict(from_attributes=True)

    admin_id: str
    patient_id: str
    drug_code: str
    admin_date: str
    dose_mg: float
    bsa_used: float
    equiv_dose_mg_m2: float
    status: str
    ordered_by: str | None
    override_reason: str | None
    voided_by: str | None
    void_reason: str | None
    voided_at: str | None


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
    status: str
    ordered_by: str | None
    override_reason: str | None
    voided_by: str | None
    void_reason: str | None
    voided_at: str | None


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
    birth_date: str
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
