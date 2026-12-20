"""Integration tests for login, Bearer guards, and SSO one-time code flow."""

from fastapi.testclient import TestClient

from anthracycline_monitor.core.config import API_V1_PREFIX


def test_unauthenticated_clinical_access_returns_401(client: TestClient) -> None:
    """Clinical endpoints must reject unauthenticated requests."""
    resp = client.get(f"{API_V1_PREFIX}/patients")
    assert resp.status_code == 401


def test_login_invalid_credentials_returns_401(client: TestClient) -> None:
    """Wrong password must fail with HTTP 401."""
    resp = client.post(
        f"{API_V1_PREFIX}/auth/login",
        json={"username": "dr_chen", "password": "wrong-password"},
    )
    assert resp.status_code == 401


def test_login_and_fetch_current_user(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    """Authenticated user can retrieve profile via /auth/me."""
    resp = client.get(f"{API_V1_PREFIX}/auth/me", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == "dr_chen"
    assert body["department"] == "血液腫瘤科"


def test_sso_code_exchange_and_replay_protection(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    """SSO code exchanges cleanly once and rejects any replay attempt."""
    code_resp = client.post(
        f"{API_V1_PREFIX}/auth/sso-code",
        headers=auth_headers,
    )
    assert code_resp.status_code == 200
    sso_data = code_resp.json()
    assert sso_data["code"].startswith("otc_")
    assert sso_data["expires_in"] == 30
    assert f"?code={sso_data['code']}" in sso_data["redirect_url"]

    # First exchange succeeds and returns a usable bearer token
    exchange_resp = client.post(
        f"{API_V1_PREFIX}/auth/exchange",
        json={"code": sso_data["code"]},
    )
    assert exchange_resp.status_code == 200
    new_token = exchange_resp.json()["access_token"]

    dash_resp = client.get(
        f"{API_V1_PREFIX}/dashboard/summary",
        headers={"Authorization": f"Bearer {new_token}"},
    )
    assert dash_resp.status_code == 200

    # Replay attempt with the same code must fail with HTTP 401
    replay_resp = client.post(
        f"{API_V1_PREFIX}/auth/exchange",
        json={"code": sso_data["code"]},
    )
    assert replay_resp.status_code == 401


def test_logout_revokes_token(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    """Logged-out bearer tokens can no longer access protected endpoints."""
    logout_resp = client.post(
        f"{API_V1_PREFIX}/auth/logout",
        headers=auth_headers,
    )
    assert logout_resp.status_code == 204

    me_resp = client.get(f"{API_V1_PREFIX}/auth/me", headers=auth_headers)
    assert me_resp.status_code == 401


def test_sso_launch_cookie_and_logout_redirect(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    """SSO launch sets HttpOnly cookie, redirects cleanly, and logout revokes it."""
    code_resp = client.post(
        f"{API_V1_PREFIX}/auth/sso-code",
        headers=auth_headers,
    )
    code = code_resp.json()["code"]

    launch_resp = client.get(
        f"{API_V1_PREFIX}/auth/sso-launch",
        params={"code": code},
        follow_redirects=False,
    )
    assert launch_resp.status_code == 302
    assert launch_resp.headers["location"] == "http://127.0.0.1:8501"
    session_cookie = launch_resp.cookies.get("cdss_session")
    assert session_cookie is not None

    # Replay of the same SSO code must be rejected
    replay_resp = client.get(
        f"{API_V1_PREFIX}/auth/sso-launch",
        params={"code": code},
        follow_redirects=False,
    )
    assert replay_resp.status_code == 401

    # Logout endpoint revokes token and redirects to login page
    client.cookies.set("cdss_session", session_cookie)
    logout_resp = client.get(
        f"{API_V1_PREFIX}/auth/sso-logout",
        follow_redirects=False,
    )
    assert logout_resp.status_code == 302
    assert logout_resp.headers["location"] == "/web/login.html"

    # Revoked token can no longer access protected endpoints
    me_resp = client.get(
        f"{API_V1_PREFIX}/auth/me",
        headers={"Authorization": f"Bearer {session_cookie}"},
    )
    assert me_resp.status_code == 401
