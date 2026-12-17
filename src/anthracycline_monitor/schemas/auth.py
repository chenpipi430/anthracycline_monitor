"""Pydantic schemas for login, RBAC profiles, SSO, and password management."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RoleCode = Literal["physician", "admin"]


class LoginRequest(BaseModel):
    """Credentials submitted by a clinical staff member."""

    username: str = Field(..., min_length=1, examples=["dr_chen"])
    password: str = Field(..., min_length=1, examples=["123456"])


class UserProfile(BaseModel):
    """Public profile for an authenticated staff user."""

    model_config = ConfigDict(from_attributes=True)

    username: str
    display_name: str
    role: str
    role_code: RoleCode
    department: str


class LoginResponse(BaseModel):
    """Issued bearer token and staff profile upon login."""

    access_token: str
    token_type: str = "bearer"
    user: UserProfile


class SSOCodeResponse(BaseModel):
    """Short-lived one-time SSO authorization code for cross-app handoff."""

    code: str
    expires_in: int
    redirect_url: str


class SSOExchangeRequest(BaseModel):
    """Payload submitted by Streamlit backend to exchange an SSO code."""

    code: str = Field(..., min_length=1)


class PasswordChangeRequest(BaseModel):
    """Payload for a logged-in user to update their own password."""

    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class AdminPasswordResetRequest(BaseModel):
    """Payload for an administrator to reset another user's password."""

    new_password: str = Field(..., min_length=6)
    reason: str = Field(..., min_length=2, examples=["忘記密碼，經核對員工編號重設"])


class PasswordActionResponse(BaseModel):
    """Confirmation returned after password change or admin reset."""

    username: str
    message: str
    revoked_sessions: int
