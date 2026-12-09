"""Unit tests for the clinical domain layer."""

from datetime import date

import pytest

from anthracycline_monitor.domain import (
    BaseBSACalculator,
    CumulativeDoseProfile,
    DoseRecord,
    DuBoisCalculator,
    InvalidClinicalValueError,
    MostellerCalculator,
    calculate_equivalent_dose,
    check_bsa_freshness,
    evaluate_risk,
    group_doses_by_patient,
    resolve_risk_thresholds,
    summarize_risk_distribution,
)


@pytest.fixture
def sample_record() -> DoseRecord:
    """Provide a typical Doxorubicin administration record."""
    return DoseRecord(
        admin_date="2026-10-01",
        drug_name="Doxorubicin",
        dose_mg=120.0,
        bsa_used=2.0,
        equiv_dose_mg_m2=60.0,
    )


@pytest.fixture
def sample_profile(sample_record: DoseRecord) -> CumulativeDoseProfile:
    """Provide a patient profile with two historical administrations."""
    second_record = DoseRecord(
        admin_date="2026-10-22",
        drug_name="Doxorubicin",
        dose_mg=120.0,
        bsa_used=2.0,
        equiv_dose_mg_m2=60.0,
    )
    return CumulativeDoseProfile(
        patient_id="P001",
        records=[sample_record, second_record],
    )


# --- ABC 與 BSA 計算測試 ---
def test_cannot_instantiate_abstract_bsa_calculator() -> None:
    """Verify Fail-Fast ABC contract prevents direct instantiation."""
    with pytest.raises(TypeError):
        BaseBSACalculator()  # type: ignore[abstract]


def test_mosteller_bsa_calculation() -> None:
    """Test Mosteller formula with exact root values (180cm, 80kg -> 2.0)."""
    calculator = MostellerCalculator()
    actual_bsa = calculator.calculate(height_cm=180.0, weight_kg=80.0)
    assert actual_bsa == 2.0


def test_dubois_bsa_calculation() -> None:
    """Test DuBois formula returns clinically expected BSA."""
    calculator = DuBoisCalculator()
    actual_bsa = calculator.calculate(height_cm=180.0, weight_kg=80.0)
    assert actual_bsa == pytest.approx(1.996, abs=0.01)


@pytest.mark.parametrize(
    ("height_cm", "weight_kg"),
    [
        (0.0, 60.0),
        (-170.0, 60.0),
        (170.0, 0.0),
        (170.0, -50.0),
    ],
)
def test_bsa_rejects_non_positive_values(height_cm: float, weight_kg: float) -> None:
    """Verify non-positive height or weight raises InvalidClinicalValueError."""
    calculator = MostellerCalculator()
    with pytest.raises(InvalidClinicalValueError):
        calculator.calculate(height_cm=height_cm, weight_kg=weight_kg)


def test_calculate_equivalent_dose_epirubicin() -> None:
    """Test Epirubicin equivalent conversion (factor 0.67)."""
    equiv = calculate_equivalent_dose(dose_mg=120.0, bsa=2.0, equiv_factor=0.67)
    assert equiv == 40.2


def test_bsa_freshness_returns_none_when_within_limit() -> None:
    """Recent measurement within 30 days should not produce a warning."""
    warning = check_bsa_freshness(
        measured_date=date(2026, 11, 20),
        reference_date=date(2026, 12, 8),
        max_age_days=30,
    )
    assert warning is None


def test_bsa_freshness_returns_warning_when_expired() -> None:
    """Measurement older than 30 days should return a warning message."""
    warning = check_bsa_freshness(
        measured_date=date(2026, 10, 1),
        reference_date=date(2026, 12, 8),
        max_age_days=30,
    )
    assert warning is not None
    assert "68 天" in warning


# --- namedtuple 與 Dunder Methods 測試 ---
def test_dose_record_is_immutable(sample_record: DoseRecord) -> None:
    """Ensure DoseRecord namedtuple cannot be mutated after creation."""
    with pytest.raises(AttributeError):
        sample_record.dose_mg = 999.0  # type: ignore[misc]


def test_profile_len_and_total_dose(sample_profile: CumulativeDoseProfile) -> None:
    """Test __len__ and cumulative total calculation."""
    assert len(sample_profile) == 2
    assert sample_profile.total_equiv_dose == 120.0


def test_profile_add_does_not_mutate_original(
    sample_profile: CumulativeDoseProfile,
) -> None:
    """Test __add__ creates a new projected profile without mutating current."""
    planned = DoseRecord(
        admin_date="2026-12-08",
        drug_name="Doxorubicin",
        dose_mg=140.0,
        bsa_used=2.0,
        equiv_dose_mg_m2=70.0,
    )
    projected = sample_profile + planned

    assert len(sample_profile) == 2
    assert sample_profile.total_equiv_dose == 120.0
    assert len(projected) == 3
    assert projected.total_equiv_dose == 190.0


def test_profile_add_rejects_invalid_type(
    sample_profile: CumulativeDoseProfile,
) -> None:
    """Adding an unsupported type should raise TypeError."""
    with pytest.raises(TypeError):
        _ = sample_profile + 50.0  # type: ignore[operator]


def test_profile_str_and_repr(sample_profile: CumulativeDoseProfile) -> None:
    """Verify __str__ and __repr__ outputs."""
    assert "P001" in str(sample_profile)
    assert "120.00" in str(sample_profile)
    assert repr(sample_profile).startswith("CumulativeDoseProfile(")


# --- ChainMap 4 層門檻、250 / 400 / 550 / 450 四級風險與建議測試 ---
def test_chainmap_patient_override_beats_elderly_policy() -> None:
    """Patient override (250 max) takes precedence and scales lower tiers."""
    thresholds = resolve_risk_thresholds(
        patient_override={"high_limit": 200.0, "max_limit": 250.0},
        patient_age=75,
        hospital_policy={
            "moderate_limit": 250.0,
            "high_limit": 400.0,
            "max_limit": 550.0,
        },
    )
    assert thresholds == {
        "moderate_limit": 150.0,
        "high_limit": 200.0,
        "max_limit": 250.0,
    }


@pytest.mark.parametrize(
    ("age", "expected_max"),
    [
        (69, 550.0),
        (70, 450.0),
        (82, 450.0),
    ],
)
def test_chainmap_elderly_age_cutoff(age: int, expected_max: float) -> None:
    """Age >= 70 lowers max_limit to 450 while inheriting 250 / 400 tiers."""
    thresholds = resolve_risk_thresholds(patient_age=age)
    assert thresholds == {
        "moderate_limit": 250.0,
        "high_limit": 400.0,
        "max_limit": expected_max,
    }


def test_chainmap_rejects_inverted_thresholds() -> None:
    """Explicitly setting moderate_limit >= high_limit must raise error."""
    with pytest.raises(InvalidClinicalValueError):
        resolve_risk_thresholds(patient_override={"moderate_limit": 420.0})


@pytest.mark.parametrize(
    ("cumulative_dose", "expected_level"),
    [
        (0.0, "SAFE"),
        (249.9, "SAFE"),
        (250.0, "MODERATE"),
        (399.9, "MODERATE"),
        (400.0, "HIGH"),
        (549.9, "HIGH"),
        (550.0, "CRITICAL"),
        (600.0, "CRITICAL"),
    ],
)
def test_evaluate_risk_vgh_4tier_boundaries(
    cumulative_dose: float,
    expected_level: str,
) -> None:
    """Test 4-tier transitions at 250 / 400 / 550 clinical boundaries."""
    assessment = evaluate_risk(cumulative_dose=cumulative_dose)
    assert assessment["risk_level"] == expected_level


@pytest.mark.parametrize(
    ("cumulative_dose", "expected_level"),
    [
        (249.9, "SAFE"),
        (250.0, "MODERATE"),
        (400.0, "HIGH"),
        (449.9, "HIGH"),
        (450.0, "CRITICAL"),
    ],
)
def test_evaluate_risk_elderly_4tier_boundaries(
    cumulative_dose: float,
    expected_level: str,
) -> None:
    """Test 4-tier transitions for patients aged >= 70 (250 / 400 / 450)."""
    elderly_limits = resolve_risk_thresholds(patient_age=70)
    assessment = evaluate_risk(
        cumulative_dose=cumulative_dose,
        thresholds=elderly_limits,
    )
    assert assessment["risk_level"] == expected_level


def test_monitoring_recommendations_match_clinical_milestones() -> None:
    """Verify clinical guidance at 250 (LVEF/GLS) and 400 (50 mg/m^2 + Dexrazoxane)."""
    moderate = evaluate_risk(cumulative_dose=260.0)
    high = evaluate_risk(cumulative_dose=420.0)

    assert "LVEF" in str(moderate["monitoring_recommendation"])
    assert "GLS" in str(moderate["monitoring_recommendation"])
    assert "50 mg/m²" in str(high["monitoring_recommendation"])
    assert "Dexrazoxane" in str(high["monitoring_recommendation"])


def test_evaluate_risk_preserves_metadata_via_wraps() -> None:
    """Confirm @audit_clinical_calc uses @wraps to preserve function metadata."""
    assert evaluate_risk.__name__ == "evaluate_risk"
    assert evaluate_risk.__doc__ is not None


def test_summarize_risk_distribution() -> None:
    """Test Counter aggregation across all 4 risk tiers."""
    summary = summarize_risk_distribution(["SAFE", "MODERATE", "CRITICAL", "SAFE"])
    assert summary == {"SAFE": 2, "MODERATE": 1, "HIGH": 0, "CRITICAL": 1}


def test_group_doses_by_patient(sample_record: DoseRecord) -> None:
    """Test defaultdict grouping by patient_id."""
    grouped = group_doses_by_patient(
        [("P001", sample_record), ("P002", sample_record), ("P001", sample_record)]
    )
    assert len(grouped["P001"]) == 2
    assert len(grouped["P002"]) == 1
