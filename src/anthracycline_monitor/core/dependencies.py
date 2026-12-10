"""Shared FastAPI dependencies for database sessions and auth guards."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from anthracycline_monitor.core.database import get_db
from anthracycline_monitor.core.security import resolve_username_from_token
from anthracycline_monitor.models import UserAccount

DbSession = Annotated[Session, Depends(get_db)]


def extract_bearer_token(
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """Extract raw bearer token from the Authorization header."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="請先登入系統。")
    return authorization.removeprefix("Bearer ").strip()


def get_current_user(
    db: DbSession,
    token: Annotated[str, Depends(extract_bearer_token)],
) -> UserAccount:
    """Validate bearer token and return the authenticated clinical user."""
    username = resolve_username_from_token(token)
    if username is None:
        raise HTTPException(status_code=401, detail="登入已逾時，請重新登入。")

    user = db.get(UserAccount, username)
    if user is None:
        raise HTTPException(status_code=401, detail="使用者帳號不存在。")
    return user


CurrentUser = Annotated[UserAccount, Depends(get_current_user)]
