"""Authentication, SSO handoff, and password management business logic."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.core.config import (
    API_V1_PREFIX,
    MIN_PASSWORD_LENGTH,
    SSO_CODE_TTL_SECONDS,
)
from anthracycline_monitor.core.security import (
    consume_sso_code,
    hash_password,
    issue_session_token,
    issue_sso_code,
    revoke_all_user_sessions,
    revoke_session_token,
    verify_password,
)
from anthracycline_monitor.domain import (
    AuthenticationError,
    InvalidClinicalValueError,
    ResourceNotFoundError,
)
from anthracycline_monitor.models import UserAccount
from anthracycline_monitor.services import audit_service


def authenticate_user(
    db: Session,
    username: str,
    password: str,
) -> dict:
    """Verify credentials and issue a bearer token, or raise AuthenticationError."""
    user = db.get(UserAccount, username.strip())
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("帳號或密碼錯誤。")

    token = issue_session_token(user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


def create_sso_handoff(username: str) -> dict:
    """Issue a 30-second single-use SSO code and server-side launch URL."""
    code = issue_sso_code(username)
    return {
        "code": code,
        "expires_in": SSO_CODE_TTL_SECONDS,
        "redirect_url": f"{API_V1_PREFIX}/auth/sso-launch?code={code}",
    }


def exchange_sso_code(db: Session, code: str) -> dict:
    """Consume a one-time SSO code and mint a fresh bearer session token."""
    username = consume_sso_code(code.strip())
    if username is None:
        raise AuthenticationError(
            "授權碼無效、已使用或超過 30 秒效期，請重新從入口登入。"
        )

    user = db.get(UserAccount, username)
    if user is None:
        raise AuthenticationError("授權碼對應的使用者帳號不存在。")

    token = issue_session_token(user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


def logout_session(token: str) -> None:
    """Revoke an active bearer session token."""
    revoke_session_token(token)


def list_users(db: Session) -> list[UserAccount]:
    """Return all registered staff accounts sorted by username."""
    stmt = select(UserAccount).order_by(UserAccount.username)
    return list(db.scalars(stmt).all())


def change_password(
    db: Session,
    user: UserAccount,
    current_password: str,
    new_password: str,
) -> dict:
    """Update a user's own password, audit the action, and revoke active tokens."""
    if not verify_password(current_password, user.password_hash):
        raise AuthenticationError("目前密碼輸入錯誤。")
    if len(new_password) < MIN_PASSWORD_LENGTH:
        raise InvalidClinicalValueError(f"新密碼長度至少需 {MIN_PASSWORD_LENGTH} 碼。")
    if new_password == current_password:
        raise InvalidClinicalValueError("新密碼不可與目前密碼相同。")

    user.password_hash = hash_password(new_password)
    audit_service.record_audit(
        db,
        actor=user,
        action="PASSWORD_CHANGED",
        target_type="USER",
        target_id=user.username,
        detail="使用者自行變更密碼並強制撤銷所有既有登入工作階段",
    )
    db.commit()
    revoked = revoke_all_user_sessions(user.username)
    return {
        "username": user.username,
        "message": "密碼已更新，所有既有工作階段均已撤銷，請重新登入。",
        "revoked_sessions": revoked,
    }


def admin_reset_password(
    db: Session,
    admin_user: UserAccount,
    target_username: str,
    new_password: str,
    reason: str,
) -> dict:
    """Allow an administrator to reset a staff password and revoke their sessions."""
    clean_username = target_username.strip()
    target = db.get(UserAccount, clean_username)
    if target is None:
        raise ResourceNotFoundError(f"使用者帳號 '{clean_username}' 不存在。")
    if len(new_password) < MIN_PASSWORD_LENGTH:
        raise InvalidClinicalValueError(f"新密碼長度至少需 {MIN_PASSWORD_LENGTH} 碼。")
    clean_reason = reason.strip()
    if not clean_reason:
        raise InvalidClinicalValueError("管理員重設密碼必須填寫原因。")

    target.password_hash = hash_password(new_password)
    audit_service.record_audit(
        db,
        actor=admin_user,
        action="PASSWORD_RESET_BY_ADMIN",
        target_type="USER",
        target_id=target.username,
        detail=f"管理員強制重設密碼（原因：{clean_reason}）",
    )
    db.commit()
    revoked = revoke_all_user_sessions(target.username)
    return {
        "username": target.username,
        "message": f"已重設 {target.username} 的密碼並撤銷其所有既有工作階段。",
        "revoked_sessions": revoked,
    }
