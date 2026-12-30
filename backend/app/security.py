"""Authentication, RBAC dependencies, HMAC entity hashing, and masking utilities."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt with a random per-user salt."""
    if not plain_password:
        raise ValueError("Password cannot be empty.")
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    subject: str,
    role: str,
    expires_minutes: int | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token with explicit expiration for an authenticated user."""
    settings = get_settings()
    if expires_delta is not None:
        delta = expires_delta
    elif expires_minutes is not None:
        delta = timedelta(minutes=expires_minutes)
    else:
        delta = timedelta(minutes=settings.access_token_expire_minutes)

    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + delta).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT access token (enforcing signature and expiry), raising HTTP 401 on failure."""
    settings = get_settings()
    try:
        return jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
            leeway=0,
            options={"require": ["exp", "sub"], "verify_exp": True},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def hash_entity(raw_entity: str, domain: str, secret: str | None = None) -> str:
    """Return a deterministic HMAC-SHA256 digest for entity history lookup without storing PII."""
    normalized = raw_entity.strip().lower()
    if not normalized:
        raise ValueError("Entity identifier cannot be empty.")
    key = (secret or get_settings().entity_hash_secret).encode("utf-8")
    msg = f"{domain.strip().lower()}:{normalized}".encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _mask_token(value: str, keep_start: int = 1, keep_end: int = 4) -> str:
    """Mask the middle of an arbitrary identifier while preserving short edges."""
    if len(value) <= keep_end:
        return "*" * len(value)
    if len(value) <= keep_start + keep_end:
        return "*" * (len(value) - keep_end) + value[-keep_end:]
    masked_len = max(4, len(value) - keep_start - keep_end)
    return f"{value[:keep_start]}{'*' * masked_len}{value[-keep_end:]}"


def mask_entity(raw_entity: str, domain: str = "custom") -> str:
    """Mask sensitive identifiers (card, bank account, email, IP, or generic ID) for display."""
    cleaned = raw_entity.strip()
    if not cleaned:
        return "****"

    if domain == "card":
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) >= 4:
            return f"****-****-****-{digits[-4:]}"
        return _mask_token(cleaned, keep_start=0, keep_end=min(4, len(cleaned)))

    if "@" in cleaned:
        local, at_domain = cleaned.split("@", 1)
        prefix = local[:2] if len(local) > 2 else local[:1]
        return f"{prefix}***@{at_domain}"

    try:
        ip_obj = ipaddress.ip_address(cleaned)
        if ip_obj.version == 4:
            octets = cleaned.split(".")
            return f"{octets[0]}.{octets[1]}.***.***"
        hextets = ip_obj.exploded.split(":")
        return f"{hextets[0]}:{hextets[1]}:****:****"
    except ValueError:
        pass

    return _mask_token(cleaned, keep_start=2 if len(cleaned) > 7 else 0, keep_end=4)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve and validate the authenticated active User from a Bearer token."""
    payload = decode_access_token(token)
    username = payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token missing subject.",
        )

    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is missing or inactive.",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """Build a FastAPI dependency enforcing server-side RBAC on routes."""

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' is not authorized for this action.",
            )
        return current_user

    return _dependency
