"""Authentication and admin-controlled user registration routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models import User, utcnow
from backend.app.schemas import LoginRequest, TokenResponse, UserCreate, UserOut
from backend.app.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from backend.app.services.audit import record_audit_log
from backend.app.services.rate_limit import LoginRateLimiter

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _get_limiter(request: Request) -> LoginRateLimiter:
    limiter = getattr(request.app.state, "login_limiter", None)
    if limiter is None:
        settings = get_settings()
        limiter = LoginRateLimiter(
            max_failures=settings.login_rate_limit_max_failures,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
        request.app.state.login_limiter = limiter
    return limiter


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate username + password with brute-force rate limiting and JWT expiry."""
    limiter = _get_limiter(request)
    client_ip = request.client.host if request.client else "unknown"
    username = payload.username.strip()

    allowed, retry_after = limiter.check_allowed(client_ip, username)
    if not allowed:
        record_audit_log(
            db=db,
            actor_user=None,
            action="auth.rate_limited",
            target_type="user",
            target_id=username,
            details={"client_ip": client_ip, "retry_after_seconds": retry_after},
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Retry in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        limiter.record_failure(client_ip, username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    limiter.record_success(client_ip, username)
    user.last_login_at = utcnow()
    record_audit_log(
        db=db,
        actor_user=user,
        action="auth.login",
        target_type="user",
        target_id=str(user.id),
        details={"role": user.role, "client_ip": client_ip},
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=user.username, role=user.role)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    """Return profile metadata for the currently authenticated user."""
    return current_user


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_roles("admin")),
) -> User:
    """Admin-only user creation endpoint with bcrypt password hashing."""
    existing = (
        db.query(User)
        .filter(
            or_(
                User.username == payload.username.strip(),
                User.email == payload.email.strip().lower(),
            )
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this username or email already exists.",
        )

    new_user = User(
        username=payload.username.strip(),
        email=payload.email.strip().lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(new_user)
    db.flush()
    record_audit_log(
        db=db,
        actor_user=current_admin,
        action="user.create",
        target_type="user",
        target_id=str(new_user.id),
        details={"username": new_user.username, "role": new_user.role},
    )
    db.commit()
    db.refresh(new_user)
    return new_user
