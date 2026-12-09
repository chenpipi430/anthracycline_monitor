"""Multi-tier risk threshold policy and cohort aggregation utilities."""

from collections import ChainMap, Counter, defaultdict

from anthracycline_monitor.domain.decorators import audit_clinical_calc
from anthracycline_monitor.domain.dose_profile import DoseRecord
from anthracycline_monitor.domain.exceptions import InvalidClinicalValueError

# 臨床四級門檻（榮總終生上限 550 + 250 心超早篩 + 400 高風險密集監控）
DEFAULT_THRESHOLDS: dict[str, float] = {
    "moderate_limit": 250.0,
    "high_limit": 400.0,
    "max_limit": 550.0,
}

# 70 歲(含)以上僅需覆寫終生上限為 450，其餘 250 / 400 透過 ChainMap 自動繼承
ELDERLY_AGE_CUTOFF: int = 70
ELDERLY_THRESHOLDS: dict[str, float] = {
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

    override = dict(patient_override or {})
    age_policy = (
        ELDERLY_THRESHOLDS
        if patient_age is not None and patient_age >= ELDERLY_AGE_CUTOFF
        else {}
    )

    policy_chain = ChainMap(
        override,
        age_policy,
        hospital_policy or {},
        DEFAULT_THRESHOLDS,
    )

    max_limit = float(policy_chain["max_limit"])
    high_limit = float(policy_chain["high_limit"])
    moderate_limit = float(policy_chain["moderate_limit"])

    # 若病人個別覆寫了較低的 max_limit / high_limit（如胸放降至 250），
    # 針對未手動指定的下層門檻自動等比例收斂，避免與預設 250 / 400 發生交錯
    if (
        "max_limit" in override
        and "high_limit" not in override
        and high_limit >= max_limit
    ):
        high_limit = round(max_limit * 0.8, 1)

    if (
        ("max_limit" in override or "high_limit" in override)
        and "moderate_limit" not in override
        and moderate_limit >= high_limit
    ):
        moderate_limit = round(high_limit * 0.75, 1)

    if moderate_limit <= 0 or high_limit <= 0 or max_limit <= 0:
        raise InvalidClinicalValueError("Threshold limits must be greater than 0.")
    if not (moderate_limit < high_limit < max_limit):
        raise InvalidClinicalValueError(
            "Thresholds must satisfy: moderate_limit < high_limit < max_limit."
        )

    return {
        "moderate_limit": moderate_limit,
        "high_limit": high_limit,
        "max_limit": max_limit,
    }


@audit_clinical_calc
def evaluate_risk(
    cumulative_dose: float,
    thresholds: dict[str, float] | None = None,
) -> dict[str, float | str]:
    """Evaluate 4-tier cardiotoxicity risk level and clinical recommendations."""
    if cumulative_dose < 0:
        raise InvalidClinicalValueError("cumulative_dose cannot be negative.")

    effective = thresholds if thresholds is not None else resolve_risk_thresholds()
    moderate_limit = effective["moderate_limit"]
    high_limit = effective["high_limit"]
    max_limit = effective["max_limit"]

    if cumulative_dose >= max_limit:
        risk_level = "CRITICAL"
        recommendation = (
            f"已達或超過終生建議上限（≥ {max_limit:.0f} mg/m²），心臟毒性風險極高！"
            "建議暫停給藥並重新評估心臟超音波（LVEF / GLS），"
            "評估替代療法或併用心臟保護劑（如 Dexrazoxane）。"
        )
    elif cumulative_dose >= high_limit:
        risk_level = "HIGH"
        recommendation = (
            f"已進入心衰竭高風險門檻（≥ {high_limit:.0f} mg/m²）。"
            "之後每增加 50 mg/m²（或每 1–2 個療程）須重新評估心臟超音波，"
            "嚴密監控是否需調整劑量、轉換藥物或加入心臟保護劑（如 Dexrazoxane）。"
        )
    elif cumulative_dose >= moderate_limit:
        risk_level = "MODERATE"
        recommendation = (
            f"已達中度風險警戒線（≥ {moderate_limit:.0f} mg/m²），"
            "遲發性心臟毒性風險顯著增加。即使無喘、水腫等症狀，"
            "建議安排心臟超音波（評估 LVEF 及 GLS）確認心肌收縮功能是否出現早期變化。"
        )
    else:
        risk_level = "SAFE"
        recommendation = "目前處於低風險區間，依常規療程監測心臟功能與體位紀錄即可。"

    utilization_pct = round((cumulative_dose / max_limit) * 100.0, 1)
    remaining_dose = round(max(0.0, max_limit - cumulative_dose), 2)

    return {
        "cumulative_dose": round(cumulative_dose, 2),
        "moderate_limit": moderate_limit,
        "high_limit": high_limit,
        "max_limit": max_limit,
        "risk_level": risk_level,
        "utilization_pct": utilization_pct,
        "remaining_dose": remaining_dose,
        "monitoring_recommendation": recommendation,
    }


def summarize_risk_distribution(risk_levels: list[str]) -> dict[str, int]:
    """Count patients in each risk category using collections.Counter."""
    counts = Counter(risk_levels)
    return {
        "SAFE": counts["SAFE"],
        "MODERATE": counts["MODERATE"],
        "HIGH": counts["HIGH"],
        "CRITICAL": counts["CRITICAL"],
    }


def group_doses_by_patient(
    entries: list[tuple[str, DoseRecord]],
) -> dict[str, list[DoseRecord]]:
    """Group (patient_id, DoseRecord) pairs using collections.defaultdict."""
    grouped: defaultdict[str, list[DoseRecord]] = defaultdict(list)
    for patient_id, record in entries:
        grouped[patient_id].append(record)
    return dict(grouped)
