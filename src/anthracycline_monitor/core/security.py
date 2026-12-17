"""Password hashing, bearer tokens, and single-use SSO authorization codes."""

import hashlib
import secrets
import time

from anthracycline_monitor.core.config import SSO_CODE_TTL_SECONDS

_ACTIVE_SESSIONS: dict[str, str] = {}
_SSO_CODES: dict[str, tuple[str, float]] = {}


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash a plain-text password with PBKDF2-HMAC-SHA256."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt.encode("utf-8"),
        100_000,
    ).hex()
    return f"{actual_salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plain-text password against a stored salt$digest hash."""
    if "$" not in stored_hash:
        return False
    salt, _ = stored_hash.split("$", maxsplit=1)
    candidate = hash_password(password, salt=salt)
    return secrets.compare_digest(candidate, stored_hash)


def issue_session_token(username: str) -> str:
    """Create and register a bearer session token."""
    token = secrets.token_urlsafe(32)
    _ACTIVE_SESSIONS[token] = username
    return token


def resolve_username_from_token(token: str) -> str | None:
    """Return the username bound to an active bearer token."""
    return _ACTIVE_SESSIONS.get(token)


def revoke_session_token(token: str) -> None:
    """Invalidate an active bearer token on logout."""
    _ACTIVE_SESSIONS.pop(token, None)


def revoke_all_user_sessions(username: str) -> int:
    """Invalidate every active bearer token belonging to a given user."""
    tokens_to_remove = [
        token for token, owner in _ACTIVE_SESSIONS.items() if owner == username
    ]
    for token in tokens_to_remove:
        _ACTIVE_SESSIONS.pop(token, None)
    return len(tokens_to_remove)


def issue_sso_code(
    username: str,
    ttl_seconds: int = SSO_CODE_TTL_SECONDS,
) -> str:
    """Generate a short-lived, single-use SSO authorization code."""
    code = f"otc_{secrets.token_urlsafe(24)}"
    expires_at = time.monotonic() + ttl_seconds
    _SSO_CODES[code] = (username, expires_at)
    return code


def consume_sso_code(code: str) -> str | None:
    """Atomically pop and validate a single-use SSO code (prevents replay)."""
    entry = _SSO_CODES.pop(code, None)
    if entry is None:
        return None
    username, expires_at = entry
    if time.monotonic() > expires_at:
        return None
    return username


def clear_all_auth_state() -> None:
    """Reset in-memory tokens and SSO codes (used for test isolation)."""
    _ACTIVE_SESSIONS.clear()
    _SSO_CODES.clear()
