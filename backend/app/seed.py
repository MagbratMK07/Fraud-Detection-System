"""Idempotent database seed helper for demo accounts, settings, and trained models."""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.models import ModelRun, SystemSetting, User
from backend.app.security import hash_password
from ml.domains import domain_registry


def sync_model_runs_from_artifacts(db: Session) -> None:
    """Sync active visible ML model metadata into model_runs and system_settings."""
    artifacts_root = PROJECT_ROOT / "ml" / "artifacts"
    if not artifacts_root.exists():
        return

    for metrics_file in sorted(artifacts_root.glob("*/metrics.json")):
        payload = json.loads(metrics_file.read_text(encoding="utf-8"))
        fraud_domain = str(payload["fraud_domain"])
        if not domain_registry.has(fraud_domain):
            continue
        meta = domain_registry.get(fraud_domain).metadata
        if not meta.visible_in_ui or meta.scoring_mode == "rules_only":
            continue

        version = str(payload["version"])
        existing = db.query(ModelRun).filter(ModelRun.version == version).first()
        trained_at = datetime.fromisoformat(payload["trained_at"])

        if existing is None:
            db.query(ModelRun).filter(
                ModelRun.fraud_domain == fraud_domain,
                ModelRun.is_active.is_(True),
            ).update({"is_active": False})

            db.add(
                ModelRun(
                    fraud_domain=fraud_domain,
                    version=version,
                    algorithm=str(payload["algorithm"]),
                    is_active=True,
                    trained_at=trained_at,
                    train_rows=int(payload.get("train_rows", 0)),
                    val_rows=int(payload.get("val_rows", 0)),
                    test_rows=int(payload.get("test_rows", 0)),
                    train_fraud_rate=float(payload.get("train_fraud_rate", 0.0)),
                    val_fraud_rate=float(payload.get("val_fraud_rate", 0.0)),
                    test_fraud_rate=float(payload.get("test_fraud_rate", 0.0)),
                    val_metrics_json=dict(payload.get("val_metrics", {})),
                    test_metrics_json=dict(payload.get("test_metrics", {})),
                    comparison_json=list(payload.get("comparison", [])),
                    feature_importance_json=list(payload.get("feature_importance", [])),
                    config_json=dict(payload.get("config", {})),
                    artifact_path=str((PROJECT_ROOT / payload["artifact_path"]).resolve()),
                )
            )

        setting = (
            db.query(SystemSetting)
            .filter(SystemSetting.fraud_domain == fraud_domain)
            .first()
        )
        if setting is not None:
            if not setting.active_model_version:
                setting.active_model_version = version
            rec_review = payload.get("recommended_review_threshold")
            rec_block = payload.get("recommended_block_threshold")
            if rec_review is not None and rec_block is not None and setting.updated_by_user_id is None:
                setting.review_threshold = float(rec_review)
                setting.block_threshold = float(rec_block)


def seed_database(db: Session) -> None:
    """Ensure default thresholds, trained model runs, and optional env-configured accounts exist."""
    settings = get_settings()

    if settings.seed_demo_users and settings.environment.lower() != "production":
        admin_pw = (settings.demo_admin_password or "").strip()
        analyst_pw = (settings.demo_analyst_password or "").strip()
        if len(admin_pw) < 8 or len(analyst_pw) < 8:
            raise RuntimeError(
                "SEED_DEMO_USERS=true requires explicit DEMO_ADMIN_PASSWORD and DEMO_ANALYST_PASSWORD "
                "(>= 8 chars each) in environment/.env; hardcoded default passwords are disabled."
            )

        demo_accounts = [
            (
                settings.demo_admin_username,
                "admin@fraudshield.local",
                "Lead Fraud Admin",
                admin_pw,
                "admin",
            ),
            (
                settings.demo_analyst_username,
                "analyst@fraudshield.local",
                "Senior Fraud Analyst",
                analyst_pw,
                "analyst",
            ),
        ]
        for username, email, full_name, password, role in demo_accounts:
            existing = db.query(User).filter(User.username == username).first()
            if existing is None:
                db.add(
                    User(
                        username=username,
                        email=email,
                        full_name=full_name,
                        password_hash=hash_password(password),
                        role=role,
                        is_active=True,
                    )
                )

    for meta in domain_registry.list_metadata(include_hidden=False):
        existing_setting = (
            db.query(SystemSetting)
            .filter(SystemSetting.fraud_domain == meta.domain_id)
            .first()
        )
        if existing_setting is None:
            db.add(
                SystemSetting(
                    fraud_domain=meta.domain_id,
                    review_threshold=meta.default_review_threshold,
                    block_threshold=meta.default_block_threshold,
                    rule_weight=1.0 if meta.scoring_mode == "rules_only" else 0.0,
                    active_model_version=f"rules-{meta.domain_id}-v1.0.0"
                    if meta.scoring_mode == "rules_only"
                    else None,
                )
            )

    db.flush()
    sync_model_runs_from_artifacts(db)
    db.commit()
