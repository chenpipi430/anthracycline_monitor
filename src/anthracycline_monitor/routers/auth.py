"""Authentication, SSO handoff, and password management endpoints."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Query
from fastapi.responses import RedirectResponse

from anthracycline_monitor.core.config import (
    SESSION_COOKIE_NAME,
    STREAMLIT_APP_URL,
)
from anthracycline_monitor.core.dependencies import (
    AdminUser,
    CurrentUser,
    DbSession,
    extract_bearer_token,
)
from anthracycline_monitor.schemas import (
    AdminPasswordResetRequest,
    LoginRequest,
    LoginResponse,
    PasswordActionResponse,
    PasswordChangeRequest,
    SSOCodeResponse,
    SSOExchangeRequest,
    UserProfile,
)
from anthracycline_monitor.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication & SSO"])


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: DbSession):
    """Authenticate credentials and issue a bearer token."""
    return auth_service.authenticate_user(
        db=db,
        username=payload.username,
        password=payload.password,
    )


@router.get("/me", response_model=UserProfile)
def read_current_user(current_user: CurrentUser):
    """Return the authenticated staff profile."""
    return current_user


@router.post("/change-password", response_model=PasswordActionResponse)
def change_password(
    payload: PasswordChangeRequest,
    current_user: CurrentUser,
    db: DbSession,
):
    """Change the current user's password and revoke all active sessions."""
    return auth_service.change_password(
        db=db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )


@router.get("/users", response_model=list[UserProfile])
def list_users(_admin: AdminUser, db: DbSession):
    """List all staff accounts (administrator only)."""
    return auth_service.list_users(db)


@router.post(
    "/users/{username}/reset-password",
    response_model=PasswordActionResponse,
)
def reset_user_password(
    username: str,
    payload: AdminPasswordResetRequest,
    admin_user: AdminUser,
    db: DbSession,
):
    """Reset a staff member's password and audit the action (administrator only)."""
    return auth_service.admin_reset_password(
        db=db,
        admin_user=admin_user,
        target_username=username,
        new_password=payload.new_password,
        reason=payload.reason,
    )


@router.post("/sso-code", response_model=SSOCodeResponse)
def issue_sso_code(current_user: CurrentUser):
    """Issue a 30-second single-use SSO code for launching Streamlit."""
    return auth_service.create_sso_handoff(current_user.username)


@router.post("/exchange", response_model=LoginResponse)
def exchange_sso_code(payload: SSOExchangeRequest, db: DbSession):
    """Exchange a single-use SSO code for a server-side bearer token."""
    return auth_service.exchange_sso_code(db=db, code=payload.code)


@router.get("/sso-launch", include_in_schema=False)
def launch_clinical_app(
    code: Annotated[str, Query(min_length=1)],
    db: DbSession,
) -> RedirectResponse:
    """Exchange one-time SSO code, set HttpOnly session cookie, and redirect."""
    result = auth_service.exchange_sso_code(db=db, code=code)
    response = RedirectResponse(url=STREAMLIT_APP_URL, status_code=302)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=result["access_token"],
        httponly=True,
        samesite="lax",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response


@router.get("/sso-logout", include_in_schema=False)
def logout_clinical_app(
    cdss_session: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    """Revoke active session token, delete cookie, and return to login page."""
    if cdss_session:
        auth_service.logout_session(cdss_session)
    response = RedirectResponse(url="/web/login.html", status_code=302)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response


@router.post("/logout", status_code=204)
def logout(token: Annotated[str, Depends(extract_bearer_token)]) -> None:
    """Invalidate the current bearer session token."""
    auth_service.logout_session(token)
