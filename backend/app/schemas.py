"""Domain-agnostic Pydantic v2 schemas for FraudShield API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

FraudDomainLiteral = Literal[
    "card",
    "bank_transfer",
    "ecommerce",
    "account_takeover",
    "custom",
]
RiskLevelLiteral = Literal["Legitimate", "Review", "Block"]
AnalystDecisionLiteral = Literal["confirmed_fraud", "marked_safe"]
UserRoleLiteral = Literal["admin", "analyst"]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str = Field(min_length=5, max_length=120)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: UserRoleLiteral = "analyst"


class UserUpdate(BaseModel):
    role: UserRoleLiteral | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=120)


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None

    model_config = {"from_attributes": True}


class ReasonItemSchema(BaseModel):
    source: Literal["model", "rule"]
    feature: str
    label: str
    impact: float
    direction: Literal["increases_risk", "decreases_risk"]
    detail: str


class RuleCheckSchema(BaseModel):
    rule_id: str
    label: str
    risk_boost: float
    detail: str


class ManualScoreRequest(BaseModel):
    fraud_domain: str = Field(min_length=1, max_length=32)
    payload: dict[str, Any] = Field(default_factory=dict)


class FraudEventOut(BaseModel):
    id: int
    external_event_id: str | None = None
    fraud_domain: str
    source: str
    batch_id: int | None = None
    event_time: datetime
    entity_masked: str
    amount: float | None = None
    currency: str | None = None
    channel: str | None = None
    location: str | None = None
    raw_attributes_json: dict[str, Any]
    engineered_features_json: dict[str, Any]
    ml_probability: float
    rule_score: float
    fraud_probability: float
    risk_level: RiskLevelLiteral
    top_reasons_json: list[ReasonItemSchema]
    triggered_rules_json: list[RuleCheckSchema]
    model_version: str
    review_threshold_used: float
    block_threshold_used: float
    ground_truth_is_fraud: int | None = None
    analyst_status: str
    reviewed_by_user_id: int | None = None
    reviewed_at: datetime | None = None
    analyst_notes: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AnalystDecisionRequest(BaseModel):
    decision: AnalystDecisionLiteral
    notes: str | None = Field(default=None, max_length=1000)


class ThresholdUpdateRequest(BaseModel):
    review_threshold: float = Field(gt=0.0, lt=1.0)
    block_threshold: float = Field(gt=0.0, lt=1.0)
    rule_weight: float = Field(default=0.20, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def check_threshold_order(self) -> "ThresholdUpdateRequest":
        if self.review_threshold >= self.block_threshold:
            raise ValueError("review_threshold must be strictly less than block_threshold.")
        return self


class DomainSettingOut(BaseModel):
    fraud_domain: str
    review_threshold: float
    block_threshold: float
    rule_weight: float
    active_model_version: str | None = None
    updated_at: datetime

    model_config = {"from_attributes": True}


class FraudEventDetailOut(FraudEventOut):
    reviewed_by_username: str | None = None


class PaginatedEventsOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[FraudEventOut]


class UploadRowErrorOut(BaseModel):
    row: int
    error: str


class UploadBatchOut(BaseModel):
    id: int
    fraud_domain: str
    filename: str
    uploaded_by_user_id: int
    column_mapping_json: dict[str, Any]
    total_rows: int
    processed_rows: int
    error_rows: int
    errors_json: list[UploadRowErrorOut]
    summary_json: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class UploadBatchResponse(BaseModel):
    batch: UploadBatchOut
    download_url: str
    events_preview: list[FraudEventOut]


class LiveFeedTickRequest(BaseModel):
    fraud_domain: str = Field(default="card", min_length=1, max_length=32)
    batch_size: int = Field(default=5, ge=1, le=50)
    offset: int = Field(default=0, ge=0)


class LiveFeedTickResponse(BaseModel):
    fraud_domain: str
    events: list[FraudEventOut]
    next_offset: int
    total_available: int
    wrapped: bool


class ModelRunOut(BaseModel):
    id: int
    fraud_domain: str
    version: str
    algorithm: str
    is_active: bool
    trained_at: datetime
    train_rows: int
    val_rows: int
    test_rows: int
    train_fraud_rate: float
    val_fraud_rate: float
    test_fraud_rate: float
    val_metrics_json: dict[str, Any]
    test_metrics_json: dict[str, Any]
    comparison_json: list[dict[str, Any]]
    feature_importance_json: list[dict[str, Any]]
    config_json: dict[str, Any]

    model_config = {"from_attributes": True}


class AuditLogOut(BaseModel):
    id: int
    actor_user_id: int | None = None
    actor_username: str
    fraud_domain: str | None = None
    action: str
    target_type: str | None = None
    target_id: str | None = None
    details_json: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


TokenResponse.model_rebuild()
