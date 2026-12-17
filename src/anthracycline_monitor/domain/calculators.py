"""Body Surface Area (BSA) calculators and dose conversion utilities."""

import math
from abc import ABC, abstractmethod
from datetime import date

from anthracycline_monitor.domain.decorators import audit_clinical_calc
from anthracycline_monitor.domain.exceptions import InvalidClinicalValueError


def _validate_positive(value: float, field_name: str) -> None:
    """Ensure a numeric clinical measurement is strictly greater than 0."""
    if value <= 0:
        raise InvalidClinicalValueError(f"{field_name} must be greater than 0.")


class BaseBSACalculator(ABC):
    """Abstract base class defining the contract for BSA calculators."""

    @abstractmethod
    def calculate(self, height_cm: float, weight_kg: float) -> float:
        """Calculate body surface area (m^2) from height (cm) and weight (kg)."""


class MostellerCalculator(BaseBSACalculator):
    """Calculate BSA using the Mosteller formula: sqrt((H * W) / 3600)."""

    @audit_clinical_calc
    def calculate(self, height_cm: float, weight_kg: float) -> float:
        """Compute BSA via the Mosteller equation."""
        _validate_positive(height_cm, "height_cm")
        _validate_positive(weight_kg, "weight_kg")
        bsa = math.sqrt((height_cm * weight_kg) / 3600.0)
        return round(bsa, 4)


class DuBoisCalculator(BaseBSACalculator):
    """Calculate BSA using the DuBois formula: 0.007184 * W^0.425 * H^0.725."""

    @audit_clinical_calc
    def calculate(self, height_cm: float, weight_kg: float) -> float:
        """Compute BSA via the DuBois equation."""
        _validate_positive(height_cm, "height_cm")
        _validate_positive(weight_kg, "weight_kg")
        bsa = 0.007184 * (weight_kg**0.425) * (height_cm**0.725)
        return round(bsa, 4)


@audit_clinical_calc
def calculate_equivalent_dose(
    dose_mg: float,
    bsa: float,
    equiv_factor: float = 1.0,
) -> float:
    """Convert raw dose (mg) into Doxorubicin-equivalent dose (mg/m^2)."""
    _validate_positive(dose_mg, "dose_mg")
    _validate_positive(bsa, "bsa")
    _validate_positive(equiv_factor, "equiv_factor")
    return round((dose_mg / bsa) * equiv_factor, 2)


def check_bsa_freshness(
    measured_date: date,
    reference_date: date,
    max_age_days: int = 30,
) -> str | None:
    """Return a warning message if the latest BSA record is older than max_age_days."""
    _validate_positive(max_age_days, "max_age_days")
    age_days = (reference_date - measured_date).days
    if age_days > max_age_days:
        return (
            f"體位量測紀錄已距今 {age_days} 天（超過 {max_age_days} 天），"
            "建議重新量測身高體重後再確認劑量。"
        )
    return None


def calculate_age(
    birth_date: date,
    reference_date: date | None = None,
) -> int:
    """Compute completed years of age from birth_date as of reference_date."""
    ref = reference_date or date.today()
    if birth_date > ref:
        raise InvalidClinicalValueError("出生日期不可晚於今日。")
    years = (
        ref.year
        - birth_date.year
        - ((ref.month, ref.day) < (birth_date.month, birth_date.day))
    )
    if years <= 0 or years > 120:
        raise InvalidClinicalValueError("計算出的病人年齡必須介於 1 至 120 歲之間。")
    return years
