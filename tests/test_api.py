"""Integration tests for FastAPI endpoints using an isolated SQLite database."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from anthracycline_monitor.data_loader import seed_database
from anthracycline_monitor.database import Base, get_db
from anthracycline_monitor.main import app


@pytest.fixture
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by a fresh temporary SQLite database."""
    db_file = tmp_path / "test_anthracycline.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    testing_session_local = sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
    )
    Base.metadata.create_all(bind=test_engine)

    with testing_session_local() as seed_session:
        seed_database(seed_session, reset=True)

    def override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_list_drug_rules_includes_vgh_cardiotoxic_drugs(client: TestClient) -> None:
    """Drug list should include all 5 VGH cardiotoxic agents with 550 limit."""
    response = client.get("/drugs")
    assert response.status_code == 200
    drugs = response.json()
    codes = [item["drug_code"] for item in drugs]
    assert codes == ["DAU", "DOX", "EPI", "IDA", "MIT"]
    assert all(item["max_limit"] == 550.0 for item in drugs)


def test_dashboard_summary_counts(client: TestClient) -> None:
    """Dashboard should summarize all 6 seeded patients across risk levels."""
    response = client.get("/dashboard/summary")
    assert response.status_code == 200
    data = response.json()
    assert data["total_patients"] == 6
    assert data["risk_counts"] == {"SAFE": 2, "WARNING": 3, "HIGH": 1}


def test_get_patient_summary_with_personalized_override_and_expired_bsa(
    client: TestClient,
) -> None:
    """P004 retains personalized 250 limit and expired BSA warning."""
    response = client.get("/patients/P004/summary")
    assert response.status_code == 200
    data = response.json()
    assert data["assessment"]["max_limit"] == 250.0
    assert data["assessment"]["risk_level"] == "WARNING"
    assert data["bsa_warning"] is not None
    assert len(data["timeline"]) == 3


def test_elderly_patient_auto_limit_450_and_block(client: TestClient) -> None:
    """P006 (age 74) auto-applies 450 limit and blocks doses exceeding 450."""
    summary_resp = client.get("/patients/P006/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["assessment"]["warning_limit"] == 360.0
    assert summary["assessment"]["max_limit"] == 450.0
    assert summary["assessment"]["risk_level"] == "WARNING"

    # Adding 100 mg DOX pushes cumulative dose to ~459 mg/m^2 (>= 450 -> HIGH)
    blocked = client.post(
        "/patients/P006/administrations",
        json={
            "drug_code": "DOX",
            "admin_date": "2026-12-09",
            "dose_mg": 100.0,
            "force_override": False,
        },
    )
    assert blocked.status_code == 409


def test_updating_patient_age_to_70_auto_tightens_limit(client: TestClient) -> None:
    """Updating P001 from age 52 to 70 immediately switches max_limit to 450."""
    update_resp = client.put("/patients/P001", json={"age": 70})
    assert update_resp.status_code == 200

    summary_resp = client.get("/patients/P001/summary")
    assert summary_resp.json()["assessment"]["max_limit"] == 450.0
    assert summary_resp.json()["assessment"]["warning_limit"] == 360.0


def test_simulate_dose_is_non_destructive(client: TestClient) -> None:
    """Pre-order simulation for P002 predicts HIGH (>550) without mutating DB."""
    sim_resp = client.post(
        "/patients/P002/simulate",
        json={"drug_code": "DOX", "dose_mg": 130.0},
    )
    assert sim_resp.status_code == 200
    sim_data = sim_resp.json()
    assert sim_data["current_assessment"]["risk_level"] == "WARNING"
    assert sim_data["projected_assessment"]["risk_level"] == "HIGH"
    assert sim_data["exceeds_max_limit"] is True

    summary_resp = client.get("/patients/P002/summary")
    assert summary_resp.json()["administration_count"] == 7


def test_simulate_missing_bsa_returns_400(client: TestClient) -> None:
    """Simulating a dose for P005 (no BSA) should return HTTP 400."""
    response = client.post(
        "/patients/P005/simulate",
        json={"drug_code": "DOX", "dose_mg": 100.0},
    )
    assert response.status_code == 400
    assert "no BSA measurement" in response.json()["detail"]


def test_administration_blocks_exceeding_limit_unless_overridden(
    client: TestClient,
) -> None:
    """Exceeding 550 limit returns 409; force_override=True allows commit."""
    blocked = client.post(
        "/patients/P002/administrations",
        json={
            "drug_code": "DOX",
            "admin_date": "2026-12-09",
            "dose_mg": 130.0,
            "force_override": False,
        },
    )
    assert blocked.status_code == 409

    overridden = client.post(
        "/patients/P002/administrations",
        json={
            "drug_code": "DOX",
            "admin_date": "2026-12-09",
            "dose_mg": 130.0,
            "force_override": True,
        },
    )
    assert overridden.status_code == 201
    assert overridden.json()["admin_id"] == "A029"


def test_measurement_creation_supports_dubois_formula(client: TestClient) -> None:
    """Recording BSA for P005 with DuBois formula should compute and persist."""
    response = client.post(
        "/patients/P005/measurements",
        json={
            "measured_date": "2026-12-09",
            "height_cm": 170.0,
            "weight_kg": 68.0,
            "formula": "DuBois",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["formula_used"] == "DuBois"
    assert data["bsa"] > 1.7


def test_validation_rejects_non_positive_dose(client: TestClient) -> None:
    """Pydantic must reject dose_mg <= 0 with HTTP 422."""
    response = client.post(
        "/patients/P001/simulate",
        json={"drug_code": "DOX", "dose_mg": 0},
    )
    assert response.status_code == 422


def test_cascade_delete_patient(client: TestClient) -> None:
    """Deleting a patient removes the record and returns 404 on re-fetch."""
    delete_resp = client.delete("/patients/P001")
    assert delete_resp.status_code == 204

    lookup_resp = client.get("/patients/P001")
    assert lookup_resp.status_code == 404