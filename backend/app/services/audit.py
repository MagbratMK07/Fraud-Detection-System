"""Shared audit logging, visible-domain guards, and scoring singleton."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.models import AuditLog, User
from backend.app.services.scoring import ScoringService
from ml.domains import FraudDomainPlugin, domain_registry

scoring_service = ScoringService()


def ensure_visible_domain(fraud_domain: str) -> FraudDomainPlugin:
    """Validate that fraud_domain exists and is enabled for UI/API operations."""
    if not domain_registry.has(fraud_domain):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported fraud domain '{fraud_domain}'.",
        )
    plugin = domain_registry.get(fraud_domain)
    if not plugin.metadata.visible_in_ui:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Fraud domain '{fraud_domain}' is hidden until suitable training data is configured.",
        )
    return plugin


def record_audit_log(
    db: Session,
    actor_user: User | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    fraud_domain: str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    """Append an immutable AuditLog entry for analyst, auth, or admin activity."""
    entry = AuditLog(
        actor_user_id=actor_user.id if actor_user else None,
        actor_username=actor_user.username if actor_user else "system",
        fraud_domain=fraud_domain,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details_json=details or {},
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry
