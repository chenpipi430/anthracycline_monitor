"""Authentication and SSO handoff business logic."""

from sqlalchemy.orm import Session

from anthracycline_monitor.core.config import (
    SSO_CODE_TTL_SECONDS,
    STREAMLIT_APP_URL,
)
from anthracycline_monitor.core.security import (
    consume_sso_code,
    issue_session_token,
    issue_sso_code,
    revoke_session_token,
    verify_password,
)
from anthracycline_monitor.models import UserAccount


def authenticate_user(
    db: Session,
    username: str,
    password: str,
) -> dict | None:
    """Verify credentials and issue a bearer token, or return None on failure."""
    user = db.get(UserAccount, username.strip())
    if user is None or not verify_password(password, user.password_hash):
        return None

    token = issue_session_token(user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


def create_sso_handoff(username: str) -> dict:
    """Issue a 30-second single-use SSO code and target redirect URL."""
    code = issue_sso_code(username)
    return {
        "code": code,
        "expires_in": SSO_CODE_TTL_SECONDS,
        "redirect_url": f"{STREAMLIT_APP_URL}/?code={code}",
    }


def exchange_sso_code(db: Session, code: str) -> dict | None:
    """Consume a one-time SSO code and mint a fresh bearer session token."""
    username = consume_sso_code(code.strip())
    if username is None:
        return None

    user = db.get(UserAccount, username)
    if user is None:
        return None

    token = issue_session_token(user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


def logout_session(token: str) -> None:
    """Revoke an active bearer session token."""
    revoke_session_token(token)
