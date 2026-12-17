"""Centralized application configuration constants."""

DATABASE_URL: str = "sqlite:///./anthracycline.db"
API_V1_PREFIX: str = "/api/v1"
BSA_MAX_AGE_DAYS: int = 30
BACKDATE_MAX_DAYS: int = 7
MIN_PASSWORD_LENGTH: int = 6
SSO_CODE_TTL_SECONDS: int = 30
SESSION_COOKIE_NAME: str = "cdss_session"
STREAMLIT_APP_URL: str = "http://127.0.0.1:8501"
