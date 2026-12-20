"""Shared FastAPI dependencies for database sessions and RBAC auth guards."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from anthracycline_monitor.core.database import get_db
from anthracycline_monitor.core.security import resolve_username_from_token
from anthracycline_monitor.domain import AuthorizationError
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


def require_roles(*allowed_roles: str) -> Callable[[UserAccount], UserAccount]:
    """Create a FastAPI dependency that restricts access to specific role_codes."""

    def _check_role(current_user: CurrentUser) -> UserAccount:
        if current_user.role_code not in allowed_roles:
            raise AuthorizationError("您目前的角色權限無法執行此操作。")
        return current_user

    return _check_role


# 階層式 RBAC：管理員繼承所有臨床操作權限，醫師維持僅限臨床端點
PhysicianUser = Annotated[
    UserAccount,
    Depends(require_roles("physician", "admin")),
]
AdminUser = Annotated[UserAccount, Depends(require_roles("admin"))]
