"""Integration tests for birth_date aging, RBAC, password, void, and audits."""

from collections.abc import Generator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from anthracycline_monitor.core.database import Base, get_db
from anthracycline_monitor.core.security import clear_all_auth_state
from anthracycline_monitor.data_loader import seed_database
from anthracycline_monitor.main import app


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    """Provide an isolated FastAPI TestClient backed by in-memory SQLite."""
    clear_all_auth_state()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )
    Base.metadata.create_all(bind=engine)
    with testing_session() as db:
        seed_database(db, reset=True)

    def _override_get_db() -> Generator[Session, None, None]:
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        clear_all_auth_state()
        engine.dispose()


def _auth_header(
    client: TestClient,
    username: str,
    password: str = "123456",
) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_rbac_separation_between_physician_and_admin(client: TestClient) -> None:
    """Verify hierarchical RBAC: admin has full access, physician is clinical-only."""
    doc_headers = _auth_header(client, "dr_chen")
    admin_headers = _auth_header(client, "admin_sys")

    # 醫師不可存取稽核日誌、帳號列表與新增藥物規則
    assert client.get("/api/v1/audit-logs", headers=doc_headers).status_code == 403
    assert client.get("/api/v1/auth/users", headers=doc_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/drugs",
            headers=doc_headers,
            json={
                "drug_code": "LIPO",
                "drug_name": "Liposomal Dox",
                "equiv_factor": 1.0,
            },
        ).status_code
        == 403
    )

    # 管理員擁有全權限：可操作臨床端點，也可管理藥物規則與檢視稽核日誌
    create_patient = client.post(
        "/api/v1/patients",
        headers=admin_headers,
        json={
            "patient_id": "P999",
            "name": "管理員測試個案",
            "birth_date": "1980-01-01",
            "sex": "M",
        },
    )
    assert create_patient.status_code == 201

    create_drug = client.post(
        "/api/v1/drugs",
        headers=admin_headers,
        json={
            "drug_code": "LIPO",
            "drug_name": "Liposomal Dox",
            "equiv_factor": 1.0,
        },
    )
    assert create_drug.status_code == 201

    logs = client.get("/api/v1/audit-logs", headers=admin_headers).json()
    assert any(log["action"] == "DRUG_CREATED" for log in logs)


def test_birth_date_dynamic_age_and_elderly_limit(client: TestClient) -> None:
    """Verify age is dynamically computed and >=70 triggers 450 mg/m^2 limit."""
    doc_headers = _auth_header(client, "dr_chen")
    today = date.today()
    seventy_birth = today.replace(year=today.year - 70).isoformat()

    resp = client.post(
        "/api/v1/patients",
        headers=doc_headers,
        json={
            "patient_id": "P070",
            "name": "高齡測試",
            "birth_date": seventy_birth,
            "sex": "F",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["age"] == 70

    summary = client.get(
        "/api/v1/patients/P070/summary",
        headers=doc_headers,
    ).json()
    assert summary["assessment"]["max_limit"] == 450.0


def test_password_change_and_admin_reset_revoke_sessions(
    client: TestClient,
) -> None:
    """Verify password updates revoke active sessions and emit audit logs."""
    doc_headers = _auth_header(client, "dr_chen")
    admin_headers = _auth_header(client, "admin_sys")

    change = client.post(
        "/api/v1/auth/change-password",
        headers=doc_headers,
        json={"current_password": "123456", "new_password": "newpass123"},
    )
    assert change.status_code == 200
    assert change.json()["revoked_sessions"] >= 1

    # 舊 Token 必須立刻失效
    assert client.get("/api/v1/auth/me", headers=doc_headers).status_code == 401

    # 新密碼可登入
    new_doc_headers = _auth_header(client, "dr_chen", "newpass123")
    assert client.get("/api/v1/auth/me", headers=new_doc_headers).status_code == 200

    # 管理員重設密碼並撤銷其既有工作階段
    reset = client.post(
        "/api/v1/auth/users/dr_chen/reset-password",
        headers=admin_headers,
        json={"new_password": "reset999", "reason": "忘記密碼經核對員工編號重設"},
    )
    assert reset.status_code == 200
    assert client.get("/api/v1/auth/me", headers=new_doc_headers).status_code == 401

    logs = client.get("/api/v1/audit-logs", headers=admin_headers).json()
    actions = {log["action"] for log in logs}
    assert "PASSWORD_CHANGED" in actions
    assert "PASSWORD_RESET_BY_ADMIN" in actions


def test_administration_safety_rules_and_void_workflow(
    client: TestClient,
) -> None:
    """Verify 7-day backdate, duplicate guard, override reason, and voiding."""
    doc_headers = _auth_header(client, "dr_chen")
    admin_headers = _auth_header(client, "admin_sys")
    today = date.today()

    # 1. 超過 7 天補登必須被擋下 (HTTP 400)
    too_old = (today - timedelta(days=10)).isoformat()
    old_resp = client.post(
        "/api/v1/patients/P001/administrations",
        headers=doc_headers,
        json={"drug_code": "DOX", "admin_date": too_old, "dose_mg": 80.0},
    )
    assert old_resp.status_code == 400

    # 2. 正常開立當日給藥成功，同日同藥重複送出必須回傳 HTTP 409
    ok_resp = client.post(
        "/api/v1/patients/P001/administrations",
        headers=doc_headers,
        json={
            "drug_code": "DOX",
            "admin_date": today.isoformat(),
            "dose_mg": 80.0,
        },
    )
    assert ok_resp.status_code == 201
    created_id = ok_resp.json()["admin_id"]
    assert ok_resp.json()["ordered_by"] == "dr_chen"

    dup_resp = client.post(
        "/api/v1/patients/P001/administrations",
        headers=doc_headers,
        json={
            "drug_code": "DOX",
            "admin_date": today.isoformat(),
            "dose_mg": 80.0,
        },
    )
    assert dup_resp.status_code == 409

    # 3. 軟作廢後累積劑量回降，且寫入 ADMIN_VOIDED 稽核
    before_void = client.get(
        "/api/v1/patients/P001/summary",
        headers=doc_headers,
    ).json()["assessment"]["cumulative_dose"]

    void_resp = client.post(
        f"/api/v1/patients/P001/administrations/{created_id}/void",
        headers=doc_headers,
        json={"reason": "當日發燒取消化療"},
    )
    assert void_resp.status_code == 200
    assert void_resp.json()["status"] == "VOIDED"

    after_void = client.get(
        "/api/v1/patients/P001/summary",
        headers=doc_headers,
    ).json()["assessment"]["cumulative_dose"]
    assert after_void < before_void

    # 4. 超標強制覆寫缺少理由回傳 400，補齊理由回傳 201 並寫入稽核
    no_reason = client.post(
        "/api/v1/patients/P003/administrations",
        headers=doc_headers,
        json={
            "drug_code": "DOX",
            "admin_date": today.isoformat(),
            "dose_mg": 100.0,
            "force_override": True,
        },
    )
    assert no_reason.status_code == 400

    with_reason = client.post(
        "/api/v1/patients/P003/administrations",
        headers=doc_headers,
        json={
            "drug_code": "DOX",
            "admin_date": today.isoformat(),
            "dose_mg": 100.0,
            "force_override": True,
            "override_reason": "LVEF 正常且併用 Dexrazoxane",
        },
    )
    assert with_reason.status_code == 201

    # 5. 已有給藥史禁止刪除 (409)，尚無給藥史之 P005 允許刪除 (204)
    assert (
        client.delete("/api/v1/patients/P001", headers=doc_headers).status_code == 409
    )
    assert (
        client.delete("/api/v1/patients/P005", headers=doc_headers).status_code == 204
    )

    logs = client.get("/api/v1/audit-logs", headers=admin_headers).json()
    actions = {log["action"] for log in logs}
    assert {"ADMIN_VOIDED", "ADMIN_OVERRIDE_CREATED", "PATIENT_DELETED"} <= actions
