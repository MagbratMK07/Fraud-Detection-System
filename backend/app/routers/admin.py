"""Admin configuration routes: domain thresholds, user management, and immutable audit logs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import AuditLog, SystemSetting, User, utcnow
from backend.app.schemas import (
    AuditLogOut,
    DomainSettingOut,
    ThresholdUpdateRequest,
    UserOut,
    UserUpdate,
)
from backend.app.security import require_roles
from backend.app.services.audit import ensure_visible_domain, record_audit_log
from ml.domains import domain_registry

router = APIRouter(prefix="/api/v1", tags=["admin"])


@router.get("/settings/thresholds", response_model=list[DomainSettingOut])
def get_domain_thresholds(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> list[SystemSetting]:
    """List threshold and rule-weight settings for active visible domains."""
    visible = domain_registry.list_ids(include_hidden=False)
    return (
        db.query(SystemSetting)
        .filter(SystemSetting.fraud_domain.in_(visible))
        .order_by(SystemSetting.id.asc())
        .all()
    )


@router.put("/settings/thresholds/{fraud_domain}", response_model=DomainSettingOut)
def update_domain_thresholds(
    fraud_domain: str,
    payload: ThresholdUpdateRequest,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_roles("admin")),
) -> SystemSetting:
    """Admin-only update of Review/Block thresholds and rule weighting per domain."""
    ensure_visible_domain(fraud_domain)
    setting = (
        db.query(SystemSetting)
        .filter(SystemSetting.fraud_domain == fraud_domain)
        .first()
    )
    if setting is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Settings row missing for domain '{fraud_domain}'.",
        )

    old_values = {
        "review_threshold": setting.review_threshold,
        "block_threshold": setting.block_threshold,
        "rule_weight": setting.rule_weight,
    }
    setting.review_threshold = payload.review_threshold
    setting.block_threshold = payload.block_threshold
    setting.rule_weight = payload.rule_weight
    setting.updated_at = utcnow()
    setting.updated_by_user_id = current_admin.id

    record_audit_log(
        db=db,
        actor_user=current_admin,
        action="settings.threshold_update",
        target_type="system_setting",
        target_id=fraud_domain,
        fraud_domain=fraud_domain,
        details={
            "old": old_values,
            "new": {
                "review_threshold": payload.review_threshold,
                "block_threshold": payload.block_threshold,
                "rule_weight": payload.rule_weight,
            },
        },
    )
    db.commit()
    db.refresh(setting)
    return setting


@router.get("/users", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles("admin")),
) -> list[User]:
    """Admin-only list of platform user accounts."""
    return db.query(User).order_by(User.id.asc()).all()


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_roles("admin")),
) -> User:
    """Admin-only user role/status/name update with self-lockout protection."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if user.id == current_admin.id:
        if payload.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrators cannot deactivate their own active account.",
            )
        if payload.role is not None and payload.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrators cannot demote their own role.",
            )

    changes: dict[str, Any] = {}
    if payload.role is not None and payload.role != user.role:
        changes["role"] = {"old": user.role, "new": payload.role}
        user.role = payload.role
    if payload.is_active is not None and payload.is_active != user.is_active:
        changes["is_active"] = {"old": user.is_active, "new": payload.is_active}
        user.is_active = payload.is_active
    if payload.full_name is not None and payload.full_name.strip() != user.full_name:
        changes["full_name"] = {"old": user.full_name, "new": payload.full_name.strip()}
        user.full_name = payload.full_name.strip()

    record_audit_log(
        db=db,
        actor_user=current_admin,
        action="user.update",
        target_type="user",
        target_id=str(user.id),
        details={"target_username": user.username, "changes": changes},
    )
    db.commit()
    db.refresh(user)
    return user


@router.get("/audit-logs")
def list_audit_logs(
    action: str | None = None,
    fraud_domain: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Admin-only query of immutable security, analyst, and settings audit entries."""
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    if fraud_domain:
        query = query.filter(AuditLog.fraud_domain == fraud_domain)

    total = int(query.count())
    items = (
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [AuditLogOut.model_validate(item) for item in items],
    }
