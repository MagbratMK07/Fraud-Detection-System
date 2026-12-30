"""Domain-agnostic SQLAlchemy ORM models for FraudShield."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware current UTC timestamp."""
    return datetime.now(timezone.utc)


class User(Base):
    """Platform operator account with RBAC role (admin or analyst)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="analyst")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelRun(Base):
    """Trained ML model artifact metadata and evaluation metrics per domain."""

    __tablename__ = "model_runs"
    __table_args__ = (
        Index("ix_model_runs_domain_active", "fraud_domain", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fraud_domain: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, index=True, nullable=False, default=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    train_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    val_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    test_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    train_fraud_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    val_fraud_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    test_fraud_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    val_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    test_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    comparison_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    feature_importance_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    artifact_path: Mapped[str] = mapped_column(String(255), nullable=False)


class SystemSetting(Base):
    """Per-domain risk threshold and scoring configuration."""

    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fraud_domain: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    review_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    block_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.75)
    rule_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.20)
    active_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class UploadBatch(Base):
    """Tracks CSV upload jobs, column mappings, row errors, and summary counts."""

    __tablename__ = "upload_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fraud_domain: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_by_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    column_mapping_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FraudEvent(Base):
    """Unified, domain-agnostic fraud event record for all input sources."""

    __tablename__ = "fraud_events"
    __table_args__ = (
        Index("ix_fraud_events_domain_entity_time", "fraud_domain", "entity_hash", "event_time"),
        Index("ix_fraud_events_domain_risk_status", "fraud_domain", "risk_level", "analyst_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    external_event_id: Mapped[str | None] = mapped_column(String(96), index=True, nullable=True)
    fraud_domain: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("upload_batches.id", ondelete="SET NULL"), index=True, nullable=True
    )

    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    entity_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    entity_masked: Mapped[str] = mapped_column(String(128), nullable=False)

    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True, default="USD")
    channel: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    location: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)

    raw_attributes_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    engineered_features_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    ml_probability: Mapped[float] = mapped_column(Float, nullable=False)
    rule_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fraud_probability: Mapped[float] = mapped_column(Float, index=True, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    top_reasons_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    triggered_rules_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    review_threshold_used: Mapped[float] = mapped_column(Float, nullable=False)
    block_threshold_used: Mapped[float] = mapped_column(Float, nullable=False)
    ground_truth_is_fraud: Mapped[int | None] = mapped_column(Integer, nullable=True)

    analyst_status: Mapped[str] = mapped_column(
        String(30), index=True, nullable=False, default="unreviewed"
    )
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analyst_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False, default=utcnow
    )

    reviewer: Mapped[User | None] = relationship("User", foreign_keys=[reviewed_by_user_id])


class AuditLog(Base):
    """Immutable audit log of analyst decisions, auth events, and admin changes."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(64), nullable=False)
    fraud_domain: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False, default=utcnow
    )
