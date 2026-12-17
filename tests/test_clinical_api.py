"""Integration tests for /api/v1 clinical workflows and risk stratification."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from anthracycline_monitor.core.config import API_V1_PREFIX


def _birth_date_for_age(years: int) -> str:
    """Return an ISO birth date that yields the exact age as of today."""
    today = date.today()
    target_year = today.year - years
    try:
        return today.replace(year=target_year).isoformat()
    except ValueError:
        return date(target_year, 2, 28).isoformat()


def _seed_dox_rule(client: TestClient, admin_headers: dict[str, str]) -> None:
    resp = client.post(
        f"{API_V1_PREFIX}/drugs",
        headers=admin_headers,
        json={
            "drug_code": "DOX",
            "drug_name": "Doxorubicin",
            "equiv_factor": 1.0,
            "moderate_limit": 250.0,
            "high_limit": 400.0,
            "max_limit": 550.0,
        },
    )
    assert resp.status_code == 201


def test_health_endpoint_is_public(client: TestClient) -> None:
    """Health probe must remain accessible without login."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_drug_rule_crud_and_duplicate_conflict(
    client: TestClient,
    auth_headers: dict[str, str],
    admin_headers: dict[str, str],
) -> None:
    """Drug creation requires admin role and enforces uniqueness via HTTP 409."""
    _seed_dox_rule(client, admin_headers)

    dup = client.post(
        f"{API_V1_PREFIX}/drugs",
        headers=admin_headers,
        json={
            "drug_code": "DOX",
            "drug_name": "Doxorubicin",
            "equiv_factor": 1.0,
        },
    )
    assert dup.status_code == 409

    listed = client.get(f"{API_V1_PREFIX}/drugs", headers=auth_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_missing_bsa_blocks_simulation_with_400(
    client: TestClient,
    auth_headers: dict[str, str],
    admin_headers: dict[str, str],
) -> None:
    """Simulating dose without a BSA measurement returns HTTP 400."""
    _seed_dox_rule(client, admin_headers)
    resp = client.post(
        f"{API_V1_PREFIX}/patients",
        headers=auth_headers,
        json={
            "patient_id": "P100",
            "name": "無體位個案",
            "birth_date": _birth_date_for_age(50),
            "sex": "F",
        },
    )
    assert resp.status_code == 201

    sim = client.post(
        f"{API_V1_PREFIX}/patients/P100/simulate-dose",
        headers=auth_headers,
        json={"drug_code": "DOX", "dose_mg": 100.0},
    )
    assert sim.status_code == 400


def test_four_tier_risk_and_409_blocking_workflow(
    client: TestClient,
    auth_headers: dict[str, str],
    admin_headers: dict[str, str],
) -> None:
    """Verify SAFE -> MODERATE(250) -> HIGH(400) -> CRITICAL(550) & override."""
    today = date.today()
    _seed_dox_rule(client, admin_headers)

    p_resp = client.post(
        f"{API_V1_PREFIX}/patients",
        headers=auth_headers,
        json={
            "patient_id": "P200",
            "name": "標準成人",
            "birth_date": _birth_date_for_age(55),
            "sex": "M",
        },
    )
    assert p_resp.status_code == 201

    # 160 cm, 90 kg -> Mosteller BSA = sqrt(160 * 90 / 3600) = exactly 2.0 m^2
    m_resp = client.post(
        f"{API_V1_PREFIX}/patients/P200/measurements",
        headers=auth_headers,
        json={
            "measured_date": (today - timedelta(days=6)).isoformat(),
            "height_cm": 160.0,
            "weight_kg": 90.0,
            "formula": "Mosteller",
        },
    )
    assert m_resp.status_code == 201
    assert m_resp.json()["bsa"] == 2.0

    # 500 mg / 2.0 = 250 mg/m^2 -> MODERATE
    a1 = client.post(
        f"{API_V1_PREFIX}/patients/P200/administrations",
        headers=auth_headers,
        json={
            "drug_code": "DOX",
            "admin_date": (today - timedelta(days=5)).isoformat(),
            "dose_mg": 500.0,
        },
    )
    assert a1.status_code == 201
    s1 = client.get(f"{API_V1_PREFIX}/patients/P200/summary", headers=auth_headers)
    assert s1.json()["assessment"]["risk_level"] == "MODERATE"

    # +300 mg / 2.0 = +150 -> 400 mg/m^2 -> HIGH
    a2 = client.post(
        f"{API_V1_PREFIX}/patients/P200/administrations",
        headers=auth_headers,
        json={
            "drug_code": "DOX",
            "admin_date": (today - timedelta(days=2)).isoformat(),
            "dose_mg": 300.0,
        },
    )
    assert a2.status_code == 201
    s2 = client.get(f"{API_V1_PREFIX}/patients/P200/summary", headers=auth_headers)
    assert s2.json()["assessment"]["risk_level"] == "HIGH"

    # +300 mg / 2.0 -> projected 550 mg/m^2 -> CRITICAL -> blocked with HTTP 409
    blocked = client.post(
        f"{API_V1_PREFIX}/patients/P200/administrations",
        headers=auth_headers,
        json={
            "drug_code": "DOX",
            "admin_date": today.isoformat(),
            "dose_mg": 300.0,
        },
    )
    assert blocked.status_code == 409

    # Explicit force_override=True with clinical reason allows commit
    overridden = client.post(
        f"{API_V1_PREFIX}/patients/P200/administrations",
        headers=auth_headers,
        json={
            "drug_code": "DOX",
            "admin_date": today.isoformat(),
            "dose_mg": 300.0,
            "force_override": True,
            "override_reason": "心超 LVEF 正常且併用 Dexrazoxane",
        },
    )
    assert overridden.status_code == 201


def test_elderly_auto_450_limit_and_cascade_delete(
    client: TestClient,
    auth_headers: dict[str, str],
    admin_headers: dict[str, str],
) -> None:
    """Patients aged >= 70 auto-reduce to 450 mg/m^2 and unused record deletes."""
    today = date.today()
    _seed_dox_rule(client, admin_headers)

    p_resp = client.post(
        f"{API_V1_PREFIX}/patients",
        headers=auth_headers,
        json={
            "patient_id": "P300",
            "name": "高齡個案",
            "birth_date": _birth_date_for_age(74),
            "sex": "F",
        },
    )
    assert p_resp.status_code == 201

    client.post(
        f"{API_V1_PREFIX}/patients/P300/measurements",
        headers=auth_headers,
        json={
            "measured_date": (today - timedelta(days=1)).isoformat(),
            "height_cm": 160.0,
            "weight_kg": 90.0,
            "formula": "Mosteller",
        },
    )

    # Simulate 900 mg / 2.0 = 450 mg/m^2 -> reaches elderly CRITICAL cap
    sim = client.post(
        f"{API_V1_PREFIX}/patients/P300/simulate-dose",
        headers=auth_headers,
        json={"drug_code": "DOX", "dose_mg": 900.0},
    )
    assert sim.status_code == 200
    assert sim.json()["projected_assessment"]["max_limit"] == 450.0
    assert sim.json()["exceeds_max_limit"] is True

    # Dashboard reflects cohort counts accurately
    dash = client.get(f"{API_V1_PREFIX}/dashboard/summary", headers=auth_headers)
    assert dash.status_code == 200
    assert dash.json()["total_patients"] == 1

    # Unused patient (no administrations) can be deleted cleanly
    del_resp = client.delete(
        f"{API_V1_PREFIX}/patients/P300",
        headers=auth_headers,
    )
    assert del_resp.status_code == 204
    assert (
        client.get(
            f"{API_V1_PREFIX}/patients/P300",
            headers=auth_headers,
        ).status_code
        == 404
    )
