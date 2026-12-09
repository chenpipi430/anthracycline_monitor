"""Multi-tier risk threshold policy and cohort aggregation utilities."""

from collections import ChainMap, Counter, defaultdict

from anthracycline_monitor.domain.decorators import audit_clinical_calc
from anthracycline_monitor.domain.dose_profile import DoseRecord
from anthracycline_monitor.domain.exceptions import InvalidClinicalValueError

# 榮總標準終生累積上限：550 mg/m^2（80% 預警門檻：440 mg/m^2）
DEFAULT_THRESHOLDS: dict[str, float] = {
    "warning_limit": 440.0,
    "max_limit": 550.0,
}

# Doxorubicin 用藥指導單張：70 歲(含)以上上限降為 450 mg/m^2（80% 預警：360 mg/m^2）
ELDERLY_AGE_CUTOFF: int = 70
ELDERLY_THRESHOLDS: dict[str, float] = {
    "warning_limit": 360.0,
    "max_limit": 450.0,
}


def resolve_risk_thresholds(
    patient_override: dict[str, float] | None = None,
    patient_age: int | None = None,
    hospital_policy: dict[str, float] | None = None,
) -> dict[str, float]:
    """Resolve effective limits using 4-tier ChainMap priority.

    Priority (highest to lowest):
    patient_override > age_policy (age >= 70) > hospital_policy > DEFAULT_THRESHOLDS.
    """
    if patient_age is not None and patient_age <= 0:
        raise InvalidClinicalValueError("patient_age must be greater than 0.")

    age_policy = (
        ELDERLY_THRESHOLDS
        if patient_age is not None and patient_age >= ELDERLY_AGE_CUTOFF
        else {}
    )

    policy_chain = ChainMap(
        patient_override or {},
        age_policy,
        hospital_policy or {},
        DEFAULT_THRESHOLDS,
    )

    warning_limit = float(policy_chain["warning_limit"])
    max_limit = float(policy_chain["max_limit"])

    if warning_limit <= 0 or max_limit <= 0:
        raise InvalidClinicalValueError("Threshold limits must be greater than 0.")
    if warning_limit >= max_limit:
        raise InvalidClinicalValueError(
            "warning_limit must be strictly less than max_limit."
        )

    return {
        "warning_limit": warning_limit,
        "max_limit": max_limit,
    }


@audit_clinical_calc
def evaluate_risk(
    cumulative_dose: float,
    thresholds: dict[str, float] | None = None,
) -> dict[str, float | str]:
    """Evaluate cardiotoxicity risk level from cumulative equivalent dose."""
    if cumulative_dose < 0:
        raise InvalidClinicalValueError("cumulative_dose cannot be negative.")

    effective = thresholds if thresholds is not None else resolve_risk_thresholds()
    warning_limit = effective["warning_limit"]
    max_limit = effective["max_limit"]

    if cumulative_dose >= max_limit:
        risk_level = "HIGH"
    elif cumulative_dose >= warning_limit:
        risk_level = "WARNING"
    else:
        risk_level = "SAFE"

    utilization_pct = round((cumulative_dose / max_limit) * 100.0, 1)
    remaining_dose = round(max(0.0, max_limit - cumulative_dose), 2)

    return {
        "cumulative_dose": round(cumulative_dose, 2),
        "warning_limit": warning_limit,
        "max_limit": max_limit,
        "risk_level": risk_level,
        "utilization_pct": utilization_pct,
        "remaining_dose": remaining_dose,
    }


def summarize_risk_distribution(risk_levels: list[str]) -> dict[str, int]:
    """Count patients in each risk category using collections.Counter."""
    counts = Counter(risk_levels)
    return {
        "SAFE": counts["SAFE"],
        "WARNING": counts["WARNING"],
        "HIGH": counts["HIGH"],
    }


def group_doses_by_patient(
    entries: list[tuple[str, DoseRecord]],
) -> dict[str, list[DoseRecord]]:
    """Group (patient_id, DoseRecord) pairs using collections.defaultdict."""
    grouped: defaultdict[str, list[DoseRecord]] = defaultdict(list)
    for patient_id, record in entries:
        grouped[patient_id].append(record)
    return dict(grouped)