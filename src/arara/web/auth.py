"""Authentication utilities — password verification and session tokens."""

from __future__ import annotations

import bcrypt
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

import arara.config as config_module

# Session token validity: 7 days
SESSION_MAX_AGE = 7 * 24 * 60 * 60


def _get_serializer() -> URLSafeTimedSerializer:
    cfg = config_module._app_config
    secret = cfg.web.secret_key if cfg else "fallback-secret"
    return URLSafeTimedSerializer(secret)


def verify_password(plain: str) -> bool:
    """Check plain password against the stored bcrypt hash."""
    cfg = config_module._app_config
    if cfg is None or not cfg.web.password_hash:
        return False
    stored_hash = cfg.web.password_hash
    return bcrypt.checkpw(plain.encode(), stored_hash.encode())


def create_session_token(user_id: int) -> str:
    """Create a signed session token containing the user ID."""
    s = _get_serializer()
    return s.dumps({"uid": user_id})


def validate_session_token(token: str) -> int | None:
    """Validate a session token. Returns user_id or None if invalid/expired."""
    s = _get_serializer()
    try:
        data = s.loads(token, max_age=SESSION_MAX_AGE)
        return data.get("uid")
    except (BadSignature, SignatureExpired):
        return None
