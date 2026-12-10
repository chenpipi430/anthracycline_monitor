"""Authentication and SSO handoff endpoints (/api/v1/auth/*)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from anthracycline_monitor.core.dependencies import (
    CurrentUser,
    DbSession,
    extract_bearer_token,
)
from anthracycline_monitor.schemas import (
    LoginRequest,
    LoginResponse,
    SSOCodeResponse,
    SSOExchangeRequest,
    UserProfile,
)
from anthracycline_monitor.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication & SSO"])


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: DbSession):
    """Authenticate credentials and issue a bearer token."""
    result = auth_service.authenticate_user(
        db=db,
        username=payload.username,
        password=payload.password,
    )
    if result is None:
        raise HTTPException(status_code=401, detail="帳號或密碼錯誤。")
    return result


@router.get("/me", response_model=UserProfile)
def read_current_user(current_user: CurrentUser):
    """Return the authenticated clinician profile."""
    return current_user


@router.post("/sso-code", response_model=SSOCodeResponse)
def issue_sso_code(current_user: CurrentUser):
    """Issue a 30-second single-use SSO code for launching Streamlit."""
    return auth_service.create_sso_handoff(current_user.username)


@router.post("/exchange", response_model=LoginResponse)
def exchange_sso_code(payload: SSOExchangeRequest, db: DbSession):
    """Exchange a single-use SSO code for a server-side bearer token."""
    result = auth_service.exchange_sso_code(db=db, code=payload.code)
    if result is None:
        raise HTTPException(
            status_code=401,
            detail="授權碼無效、已使用或超過 30 秒效期，請重新從入口登入。",
        )
    return result


@router.post("/logout", status_code=204)
def logout(token: Annotated[str, Depends(extract_bearer_token)]) -> None:
    """Invalidate the current bearer session token."""
    auth_service.logout_session(token)
