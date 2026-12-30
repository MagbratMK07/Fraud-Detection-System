"""Tests for multi-domain plugin registry, security utilities, ORM schema, and API health."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.app.database import build_engine, get_db, init_db
from backend.app.main import create_app
from backend.app.models import AuditLog, FraudEvent, ModelRun, SystemSetting, User
from backend.app.schemas import ThresholdUpdateRequest
from backend.app.security import (
    create_access_token,
    decode_access_token,
    hash_entity,
    hash_password,
    mask_entity,
    verify_password,
)
from backend.app.services.scoring import (
    ModelNotTrainedError,
    ScoringService,
    classify_risk_level,
    combine_ml_and_rules,
)
from ml.domains.base import (
    DomainFieldSpec,
    DomainMetadata,
    DomainRegistry,
    FraudDomainPlugin,
    NormalizedEvent,
    PriorEventRecord,
    ReasonItem,
    RuleCheckResult,
    domain_registry,
)
from ml.features_common import compute_strict_prior_velocity, haversine_km
from ml.explore import summarize_csv
from ml.rules_common import check_amount_spike, check_velocity_burst


class _DummyDomainPlugin(FraudDomainPlugin):
    @property
    def metadata(self) -> DomainMetadata:
        return DomainMetadata(
            domain_id="dummy_test",
            display_name="Dummy Test Domain",
            description="Plugin contract test domain",
            entity_label="Account ID",
            fields=(
                DomainFieldSpec(
                    name="entity_id",
                    label="Account ID",
                    field_type="string",
                    sensitive=True,
                ),
            ),
        )

    def validate_and_normalize(self, payload: dict[str, Any]) -> NormalizedEvent:
        return NormalizedEvent(
            fraud_domain="dummy_test",
            raw_entity_id=str(payload["entity_id"]),
            event_time=datetime.now(timezone.utc),
            amount=payload.get("amount"),
            currency="USD",
            channel=payload.get("channel"),
            location=payload.get("location"),
            attributes=dict(payload),
        )

    def extract_features(
        self,
        event: NormalizedEvent,
        prior_events: list[PriorEventRecord],
        fallback_avg_amount: float | None = None,
    ) -> dict[str, float | int | str]:
        return {"prior_count": len(prior_events), "amount": float(event.amount or 0.0)}

    def evaluate_rules(
        self,
        event: NormalizedEvent,
        features: dict[str, float | int | str],
    ) -> list[RuleCheckResult]:
        if float(features["amount"]) > 1000:
            return [
                RuleCheckResult(
                    rule_id="high_amt",
                    label="High amount",
                    risk_boost=0.25,
                    detail="Amount exceeds 1000",
                )
            ]
        return []


def test_domain_registry_contract() -> None:
    registry = DomainRegistry()
    plugin = _DummyDomainPlugin()
    registry.register(plugin)

    assert registry.has("dummy_test")
    assert registry.list_ids() == ["dummy_test"]
    resolved = registry.get("dummy_test")
    normalized = resolved.validate_and_normalize({"entity_id": "ACC-987654", "amount": 1500})
    sanitized = resolved.sanitize_raw_attributes(normalized)
    assert "entity_id" not in sanitized
    assert sanitized["amount"] == 1500
    features = resolved.extract_features(normalized, [])
    assert features["prior_count"] == 0
    assert len(resolved.evaluate_rules(normalized, features)) == 1

    with pytest.raises(KeyError):
        registry.get("nonexistent_domain")


def test_security_hashing_masking_and_jwt() -> None:
    pw_hash = hash_password("SecurePass!23")
    assert pw_hash != "SecurePass!23"
    assert verify_password("SecurePass!23", pw_hash)
    assert not verify_password("WrongPass", pw_hash)

    token = create_access_token(subject="alice", role="analyst", expires_minutes=15)
    claims = decode_access_token(token)
    assert claims["sub"] == "alice"
    assert claims["role"] == "analyst"

    assert mask_entity("4532015112830366", domain="card") == "****-****-****-0366"
    assert mask_entity("mayank.kapoor@okaxis", domain="bank_transfer") == "ma***@okaxis"
    assert mask_entity("192.168.14.88", domain="account_takeover") == "192.168.***.***"

    import secrets as _secrets

    test_hmac_key = _secrets.token_hex(16)
    h1 = hash_entity("4532015112830366", domain="card", secret=test_hmac_key)
    h2 = hash_entity("4532015112830366", domain="card", secret=test_hmac_key)
    h3 = hash_entity("4532015112830366", domain="bank_transfer", secret=test_hmac_key)
    assert h1 == h2
    assert h1 != h3
    assert "4532" not in h1


def test_orm_schema_supports_monetary_and_non_monetary_events(tmp_path) -> None:
    db_file = tmp_path / "test_fundamentals.db"
    test_engine = build_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(test_engine)
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)

    with TestingSession() as db:
        user = User(
            username="admin_test",
            email="admin@fraudshield.local",
            full_name="Test Admin",
            password_hash=hash_password("Pass123!"),
            role="admin",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        setting = SystemSetting(
            fraud_domain="account_takeover",
            review_threshold=0.30,
            block_threshold=0.70,
            updated_by_user_id=user.id,
        )
        model_run = ModelRun(
            fraud_domain="account_takeover",
            version="ato-xgb-v1",
            algorithm="xgboost",
            is_active=True,
            artifact_path="ml/artifacts/account_takeover/model.joblib",
        )
        event = FraudEvent(
            fraud_domain="account_takeover",
            source="manual",
            event_time=datetime.now(timezone.utc),
            entity_hash=hash_entity("alice@example.com", "account_takeover", "secret"),
            entity_masked=mask_entity("alice@example.com", "account_takeover"),
            amount=None,
            currency=None,
            channel="web_login",
            location="Berlin, DE",
            raw_attributes_json={"is_new_device": True, "failed_attempts_1h": 4},
            engineered_features_json={"failed_attempts_1h": 4},
            ml_probability=0.78,
            rule_score=0.15,
            fraud_probability=0.88,
            risk_level="Block",
            model_version="ato-xgb-v1",
            review_threshold_used=0.30,
            block_threshold_used=0.70,
        )
        audit = AuditLog(
            actor_user_id=user.id,
            actor_username=user.username,
            fraud_domain="account_takeover",
            action="event.scored",
            target_type="fraud_event",
            target_id="1",
        )
        db.add_all([setting, model_run, event, audit])
        db.commit()

        fetched = db.query(FraudEvent).filter_by(fraud_domain="account_takeover").one()
        assert fetched.amount is None
        assert fetched.entity_masked == "al***@example.com"
        assert fetched.risk_level == "Block"


def test_health_and_domains_endpoints(tmp_path) -> None:
    db_file = tmp_path / "api_test.db"
    test_engine = build_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)

    app = create_app(engine_override=test_engine, session_factory=TestingSession)

    def _override_get_db():
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        res = client.get("/api/v1/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert body["simulated_data_mode"] is True

        domains_res = client.get("/api/v1/domains")
        assert domains_res.status_code == 200
        assert "domains" in domains_res.json()

    from backend.app.config import get_settings

    settings = get_settings()
    with TestingSession() as db:
        usernames = {u.username for u in db.query(User).all()}
        assert {settings.demo_admin_username, settings.demo_analyst_username}.issubset(usernames)


def test_strict_prior_velocity_blocks_future_leakage() -> None:
    now = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
    records = [
        PriorEventRecord(event_time=now - timedelta(minutes=20), amount=100.0),
        PriorEventRecord(event_time=now - timedelta(hours=5), amount=300.0),
        # Same timestamp and future timestamp MUST be ignored (no leakage)
        PriorEventRecord(event_time=now, amount=9999.0),
        PriorEventRecord(event_time=now + timedelta(minutes=10), amount=8888.0),
    ]
    stats = compute_strict_prior_velocity(now, 800.0, records, fallback_avg_amount=50.0)
    assert stats["tx_count_1h"] == 1.0
    assert stats["spend_1h"] == 100.0
    assert stats["tx_count_24h"] == 2.0
    assert stats["spend_24h"] == 400.0
    assert stats["entity_past_avg_amt"] == 200.0
    assert stats["amt_to_avg_ratio"] == 4.0

    # Great-circle sanity check (approx NYC to LA ~ 3935 km)
    dist = haversine_km(40.7128, -74.0060, 34.0522, -118.2437)
    assert 3900.0 < dist < 4000.0


def test_threshold_schema_rejects_invalid_order() -> None:
    valid = ThresholdUpdateRequest(review_threshold=0.35, block_threshold=0.75, rule_weight=0.2)
    assert valid.review_threshold == 0.35

    with pytest.raises(ValueError):
        ThresholdUpdateRequest(review_threshold=0.80, block_threshold=0.70, rule_weight=0.2)


class _StubPredictor:
    version = "dummy-xgb-v0"

    def predict_proba_and_reasons(
        self,
        features: dict[str, float | int | str],
    ) -> tuple[float, list[ReasonItem]]:
        prob = 0.65 if float(features.get("amount", 0.0)) > 1000 else 0.12
        return (
            prob,
            [
                ReasonItem(
                    source="model",
                    feature="amount",
                    label="Amount",
                    impact=0.45,
                    direction="increases_risk" if prob >= 0.5 else "decreases_risk",
                    detail=f"amount={features.get('amount')}",
                )
            ],
        )


def test_scoring_service_end_to_end_and_missing_model_error(tmp_path) -> None:
    db_file = tmp_path / "scoring_test.db"
    test_engine = build_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(test_engine)
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)

    plugin = _DummyDomainPlugin()
    domain_registry.register(plugin)
    try:
        service_with_stub = ScoringService(
            predictor_resolver=lambda _db, _dom: _StubPredictor()
        )
        strict_service = ScoringService()

        with TestingSession() as db:
            e1 = service_with_stub.score_event(
                db=db,
                fraud_domain="dummy_test",
                raw_payload={"entity_id": "ACC-11112222", "amount": 250.0, "channel": "web"},
                source="manual",
            )
            assert e1.risk_level == "Legitimate"
            assert e1.engineered_features_json["prior_count"] == 0
            assert "entity_id" not in e1.raw_attributes_json
            assert e1.entity_masked.endswith("2222")

            e2 = service_with_stub.score_event(
                db=db,
                fraud_domain="dummy_test",
                raw_payload={"entity_id": "ACC-11112222", "amount": 1800.0, "channel": "web"},
                source="manual",
            )
            assert e2.engineered_features_json["prior_count"] == 1
            assert e2.rule_score == 0.25
            assert e2.risk_level in ("Review", "Block")
            assert len(e2.top_reasons_json) >= 1

            with pytest.raises(ModelNotTrainedError):
                strict_service.score_event(
                    db=db,
                    fraud_domain="dummy_test",
                    raw_payload={"entity_id": "ACC-11112222", "amount": 50.0},
                    source="manual",
                )
    finally:
        domain_registry.unregister("dummy_test")

    assert combine_ml_and_rules(0.50, 0.0, 0.2) == 0.5
    assert classify_risk_level(0.75, 0.35, 0.75) == "Block"

    burst = check_velocity_burst(4, threshold_count=3)
    spike = check_amount_spike(950.0, past_avg=150.0, amt_to_avg_ratio=6.33, prior_count_total=5)
    assert burst is not None and burst.rule_id == "velocity_burst_1h"
    assert spike is not None and spike.rule_id == "amount_spike_vs_avg"
    assert check_amount_spike(950.0, past_avg=150.0, amt_to_avg_ratio=6.33, prior_count_total=0) is None


def test_config_rejects_missing_or_placeholder_secrets(monkeypatch, tmp_path) -> None:
    from pydantic import ValidationError
    from backend.app.config import Settings

    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("ENTITY_HASH_SECRET", raising=False)

    # Missing secrets fail validation (no hardcoded fallback defaults)
    with pytest.raises(ValidationError):
        Settings(_env_file=empty_env)

    # Placeholder secrets rejected even when >= 32 chars
    with pytest.raises(ValidationError):
        Settings(
            _env_file=empty_env,
            secret_key="dev-only-placeholder-key-that-is-long-enough",
            entity_hash_secret="another-valid-random-key-32bytes-minimum!",
        )


def test_explore_summarize_csv(tmp_path) -> None:
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("id,amount,is_fraud\n1,50.0,0\n2,900.0,1\n", encoding="utf-8")
    summary = summarize_csv(csv_path)
    assert summary["rows_loaded"] == 2
    assert summary["target_column"] == "is_fraud"
    assert summary["fraud_rate"] == 0.5



