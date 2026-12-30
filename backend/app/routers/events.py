"""Alerts queue, searchable transaction history, detail, CSV export, and analyst decisions."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import FraudEvent, User, utcnow
from backend.app.schemas import (
    AnalystDecisionRequest,
    FraudEventDetailOut,
    FraudEventOut,
    PaginatedEventsOut,
)
from backend.app.security import require_roles
from backend.app.services.audit import ensure_visible_domain, record_audit_log
from backend.app.services.csv_utils import stream_events_csv
from ml.domains import domain_registry
from ml.features_common import parse_event_datetime

router = APIRouter(prefix="/api/v1", tags=["events"])


def _apply_event_filters(
    query: Any,
    fraud_domain: str | None = None,
    risk_level: str | None = None,
    analyst_status: str | None = None,
    source: str | None = None,
    search: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
) -> Any:
    visible_domains = domain_registry.list_ids(include_hidden=False)
    if fraud_domain:
        ensure_visible_domain(fraud_domain)
        query = query.filter(FraudEvent.fraud_domain == fraud_domain)
    else:
        query = query.filter(FraudEvent.fraud_domain.in_(visible_domains))

    if risk_level:
        query = query.filter(FraudEvent.risk_level == risk_level)
    if analyst_status:
        query = query.filter(FraudEvent.analyst_status == analyst_status)
    if source:
        query = query.filter(FraudEvent.source == source)

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                FraudEvent.entity_masked.ilike(term),
                FraudEvent.channel.ilike(term),
                FraudEvent.location.ilike(term),
                FraudEvent.external_event_id.ilike(term),
                FraudEvent.model_version.ilike(term),
                cast(FraudEvent.id, String).ilike(term),
            )
        )

    if date_from and date_from.strip():
        try:
            dt_from = parse_event_datetime(date_from)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        query = query.filter(FraudEvent.event_time >= dt_from)

    if date_to and date_to.strip():
        try:
            dt_to = parse_event_datetime(date_to)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        query = query.filter(FraudEvent.event_time <= dt_to)

    if min_amount is not None:
        query = query.filter(FraudEvent.amount.is_not(None), FraudEvent.amount >= min_amount)
    if max_amount is not None:
        query = query.filter(FraudEvent.amount.is_not(None), FraudEvent.amount <= max_amount)

    return query


def _to_detail_out(event: FraudEvent, db: Session) -> FraudEventDetailOut:
    reviewer_name: str | None = None
    if event.reviewed_by_user_id is not None:
        reviewer = db.query(User).filter(User.id == event.reviewed_by_user_id).first()
        reviewer_name = reviewer.username if reviewer else None
    base = FraudEventOut.model_validate(event).model_dump()
    return FraudEventDetailOut(**base, reviewed_by_username=reviewer_name)


@router.get("/alerts", response_model=PaginatedEventsOut)
def list_alerts_queue(
    fraud_domain: str | None = None,
    risk_level: str | None = None,
    source: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> PaginatedEventsOut:
    """Return unreviewed Review & Block events prioritized for analyst triage."""
    query = db.query(FraudEvent).filter(
        FraudEvent.analyst_status == "unreviewed",
        FraudEvent.risk_level.in_(["Review", "Block"]),
    )
    query = _apply_event_filters(
        query,
        fraud_domain=fraud_domain,
        risk_level=risk_level,
        source=source,
    )
    total = int(query.count())
    items = (
        query.order_by(FraudEvent.fraud_probability.desc(), FraudEvent.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return PaginatedEventsOut(
        total=total,
        limit=limit,
        offset=offset,
        items=[FraudEventOut.model_validate(item) for item in items],
    )


@router.get("/events", response_model=PaginatedEventsOut)
def list_history_events(
    fraud_domain: str | None = None,
    risk_level: str | None = None,
    analyst_status: str | None = None,
    source: str | None = None,
    search: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    sort_by: str = Query(default="created_at", pattern="^(created_at|event_time|fraud_probability|amount)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> PaginatedEventsOut:
    """Search, filter, sort, and paginate all scored events across visible domains."""
    query = _apply_event_filters(
        db.query(FraudEvent),
        fraud_domain=fraud_domain,
        risk_level=risk_level,
        analyst_status=analyst_status,
        source=source,
        search=search,
        date_from=date_from,
        date_to=date_to,
        min_amount=min_amount,
        max_amount=max_amount,
    )
    total = int(query.count())

    sort_col = {
        "created_at": FraudEvent.created_at,
        "event_time": FraudEvent.event_time,
        "fraud_probability": FraudEvent.fraud_probability,
        "amount": FraudEvent.amount,
    }[sort_by]
    order_clause = sort_col.asc() if sort_dir == "asc" else sort_col.desc()
    items = (
        query.order_by(order_clause, FraudEvent.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return PaginatedEventsOut(
        total=total,
        limit=limit,
        offset=offset,
        items=[FraudEventOut.model_validate(item) for item in items],
    )


@router.get("/events/export")
def export_filtered_events_csv(
    fraud_domain: str | None = None,
    risk_level: str | None = None,
    analyst_status: str | None = None,
    source: str | None = None,
    search: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
):
    """Export filtered History events as a formula-safe CSV with masked entities."""
    query = _apply_event_filters(
        db.query(FraudEvent),
        fraud_domain=fraud_domain,
        risk_level=risk_level,
        analyst_status=analyst_status,
        source=source,
        search=search,
        date_from=date_from,
        date_to=date_to,
        min_amount=min_amount,
        max_amount=max_amount,
    )
    rows = query.order_by(FraudEvent.created_at.desc(), FraudEvent.id.desc()).limit(10_000).all()
    suffix = fraud_domain or "all_domains"
    return stream_events_csv(rows, filename=f"fraudshield_history_{suffix}.csv")


@router.get("/events/{event_id}", response_model=FraudEventDetailOut)
def get_event_detail(
    event_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> FraudEventDetailOut:
    """Return full event details, top-3 SHAP/rule explanations, and review metadata."""
    event = db.query(FraudEvent).filter(FraudEvent.id == event_id).first()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fraud event not found.")
    return _to_detail_out(event, db)


@router.post("/events/{event_id}/decision", response_model=FraudEventDetailOut)
def record_analyst_decision(
    event_id: int,
    payload: AnalystDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "analyst")),
) -> FraudEventDetailOut:
    """Confirm Fraud or Mark Safe for an event and write an immutable AuditLog entry."""
    event = db.query(FraudEvent).filter(FraudEvent.id == event_id).first()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fraud event not found.")

    previous_status = event.analyst_status
    event.analyst_status = payload.decision
    event.reviewed_by_user_id = current_user.id
    event.reviewed_at = utcnow()
    event.analyst_notes = payload.notes.strip() if payload.notes else None

    record_audit_log(
        db=db,
        actor_user=current_user,
        action="event.decision",
        target_type="fraud_event",
        target_id=str(event.id),
        fraud_domain=event.fraud_domain,
        details={
            "previous_status": previous_status,
            "decision": payload.decision,
            "risk_level": event.risk_level,
            "fraud_probability": event.fraud_probability,
            "has_notes": bool(event.analyst_notes),
        },
    )
    db.commit()
    db.refresh(event)
    return _to_detail_out(event, db)
