"""Shared pytest fixtures for isolated API and authentication testing."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from anthracycline_monitor.core.config import API_V1_PREFIX
from anthracycline_monitor.core.database import Base, get_db
from anthracycline_monitor.core.security import (
    clear_all_auth_state,
    hash_password,
)
from anthracycline_monitor.main import app
from anthracycline_monitor.models import UserAccount


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by a fresh, isolated temporary SQLite DB."""
    db_file = tmp_path / "test_monitor.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
    )
    Base.metadata.create_all(bind=test_engine)

    with TestingSession() as seed_db:
        seed_db.add_all(
            [
                UserAccount(
                    username="dr_chen",
                    password_hash=hash_password("123456"),
                    display_name="陳醫師",
                    role="腫瘤內科主治醫師",
                    role_code="physician",
                    department="血液腫瘤科",
                ),
                UserAccount(
                    username="admin_sys",
                    password_hash=hash_password("123456"),
                    display_name="系統管理員",
                    role="資訊系統管理員",
                    role_code="admin",
                    department="資訊部",
                ),
            ]
        )
        seed_db.commit()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    clear_all_auth_state()
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    clear_all_auth_state()
    test_engine.dispose()


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    """Log in as dr_chen (physician) and return Bearer authorization headers."""
    resp = client.post(
        f"{API_V1_PREFIX}/auth/login",
        json={"username": "dr_chen", "password": "123456"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_headers(client: TestClient) -> dict[str, str]:
    """Log in as admin_sys (admin) and return Bearer authorization headers."""
    resp = client.post(
        f"{API_V1_PREFIX}/auth/login",
        json={"username": "admin_sys", "password": "123456"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
