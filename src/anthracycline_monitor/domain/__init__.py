"""Public clinical domain API for anthracycline dose monitoring."""

from anthracycline_monitor.domain.calculators import (
    BaseBSACalculator,
    DuBoisCalculator,
    MostellerCalculator,
    calculate_age,
    calculate_equivalent_dose,
    check_bsa_freshness,
)
from anthracycline_monitor.domain.decorators import audit_clinical_calc
from anthracycline_monitor.domain.dose_profile import (
    CumulativeDoseProfile,
    DoseRecord,
)
from anthracycline_monitor.domain.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ClinicalConflictError,
    DoseLimitExceededError,
    DoseMonitorError,
    DuplicateResourceError,
    InvalidClinicalValueError,
    MissingBSAError,
    ResourceNotFoundError,
)
from anthracycline_monitor.domain.risk_policy import (
    DEFAULT_THRESHOLDS,
    ELDERLY_AGE_CUTOFF,
    ELDERLY_THRESHOLDS,
    evaluate_risk,
    group_doses_by_patient,
    resolve_risk_thresholds,
    summarize_risk_distribution,
)

__all__ = [
    "AuthenticationError",
    "AuthorizationError",
    "BaseBSACalculator",
    "ClinicalConflictError",
    "CumulativeDoseProfile",
    "DEFAULT_THRESHOLDS",
    "DoseLimitExceededError",
    "DoseMonitorError",
    "DoseRecord",
    "DuBoisCalculator",
    "DuplicateResourceError",
    "ELDERLY_AGE_CUTOFF",
    "ELDERLY_THRESHOLDS",
    "InvalidClinicalValueError",
    "MissingBSAError",
    "MostellerCalculator",
    "ResourceNotFoundError",
    "audit_clinical_calc",
    "calculate_age",
    "calculate_equivalent_dose",
    "check_bsa_freshness",
    "evaluate_risk",
    "group_doses_by_patient",
    "resolve_risk_thresholds",
    "summarize_risk_distribution",
]
