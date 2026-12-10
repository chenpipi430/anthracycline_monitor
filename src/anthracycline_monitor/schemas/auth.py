"""Pydantic schemas for login, session profiles, and SSO code exchange."""

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Credentials submitted by a clinical staff member."""

    username: str = Field(..., min_length=1, examples=["dr_chen"])
    password: str = Field(..., min_length=1, examples=["123456"])


class UserProfile(BaseModel):
    """Public profile for an authenticated clinician."""

    model_config = ConfigDict(from_attributes=True)

    username: str
    display_name: str
    role: str
    department: str


class LoginResponse(BaseModel):
    """Issued bearer token and clinician profile upon login."""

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
