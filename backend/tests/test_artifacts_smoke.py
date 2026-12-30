"""Smoke tests verifying trained active artifacts, rules-only ATO, and SHAP scoring."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from backend.app.database import build_engine, init_db
from backend.app.models import ModelRun, SystemSetting
from backend.app.seed import seed_database
from backend.app.services.scoring import ScoringService

ARTIFACTS_DIR = Path(__file__).resolve().parents[2] / "ml" / "artifacts"


def test_active_domain_artifacts_sync_calibration_shap_and_rules_only(tmp_path) -> None:
    ml_domains = {"card", "bank_transfer"}
    for domain in ml_domains:
        assert (ARTIFACTS_DIR / domain / "model.joblib").exists()
        assert (ARTIFACTS_DIR / domain / "metrics.json").exists()
        assert (ARTIFACTS_DIR / domain / "replay_sample.csv").exists()

        metrics_data = json.loads((ARTIFACTS_DIR / domain / "metrics.json").read_text(encoding="utf-8"))
        assert "val_calibration" in metrics_data
        assert "val_thresholds" in metrics_data
        assert "test_calibration" in metrics_data
        assert "test_money_impact" in metrics_data
        if domain == "card":
            assert metrics_data.get("error_analysis")
        if domain == "bank_transfer":
            cfg = metrics_data.get("config", {})
            assert cfg.get("maturity") == "experimental"
            assert "sampling_methodology" in cfg
            assert "ablation_without_drain" in cfg

    # Account takeover runs cleanly as deterministic rules-only (no ML model artifact)
    assert (ARTIFACTS_DIR / "account_takeover" / "rules_spec.json").exists()
    assert (ARTIFACTS_DIR / "account_takeover" / "replay_sample.csv").exists()
    assert not (ARTIFACTS_DIR / "account_takeover" / "model.joblib").exists()
    rules_spec = json.loads((ARTIFACTS_DIR / "account_takeover" / "rules_spec.json").read_text(encoding="utf-8"))
    assert rules_spec.get("score_label") == "rule score"

    # Hidden domains have no active trained artifacts
    for hidden_dom in ("ecommerce", "custom"):
        assert not (ARTIFACTS_DIR / hidden_dom).exists()

    eng = build_engine(f"sqlite:///{(tmp_path / 'smoke_models.db').as_posix()}")
    init_db(eng)
    S = sessionmaker(bind=eng, autoflush=False, autocommit=False)

    scorer = ScoringService()
    with S() as db:
        seed_database(db)
        runs = db.query(ModelRun).filter(ModelRun.is_active.is_(True)).all()
        assert {r.fraud_domain for r in runs} == ml_domains

        settings = db.query(SystemSetting).all()
        assert {s.fraud_domain for s in settings} == {"card", "bank_transfer", "account_takeover"}
        setting_map = {s.fraud_domain: s for s in settings}
        assert setting_map["card"].active_model_version is not None
        assert setting_map["card"].review_threshold == 0.30
        assert setting_map["card"].block_threshold == 0.75
        assert setting_map["bank_transfer"].active_model_version is not None
        assert setting_map["bank_transfer"].block_threshold >= 0.75
        assert setting_map["account_takeover"].active_model_version == "rules-account_takeover-v1.0.0"
        assert setting_map["account_takeover"].rule_weight == 1.0

        sample_payloads = {
            "card": {
                "cc_num": "4532015112830366",
                "trans_date_trans_time": "2026-12-30T02:30:00Z",
                "amt": 1150.0,
                "category": "shopping_net",
                "lat": 41.88,
                "long": -87.63,
                "merch_lat": 25.76,
                "merch_long": -80.19,
                "customer_age": 31,
            },
            "bank_transfer": {
                "origin_account": "C1231006815",
                "event_time": "2026-12-30T14:20:00Z",
                "amount": 181000.0,
                "transfer_type": "TRANSFER",
                "oldbalance_org": 181000.0,
                "dest_account": "C1666544295",
                "oldbalance_dest": 0.0,
            },
            "account_takeover": {
                "user_id": "analyst@fintech.io",
                "timestamp": "2026-12-30T02:45:00Z",
                "country": "Germany",
                "device_type": "Desktop",
                "operating_system": "Linux",
                "browser": "Firefox",
                "login_success": 1,
                "failed_attempts": 6,
                "vpn_used": 1,
                "new_device": 1,
            },
        }

        for domain, payload in sample_payloads.items():
            evt = scorer.score_event(
                db=db,
                fraud_domain=domain,
                raw_payload=payload,
                source="manual",
            )
            assert evt.fraud_domain == domain
            assert 0.0 <= evt.fraud_probability <= 1.0
            assert evt.risk_level in ("Legitimate", "Review", "Block")
            assert 1 <= len(evt.top_reasons_json) <= 3
            assert evt.entity_masked != payload.get("cc_num", payload.get("user_id", ""))
            if domain in ml_domains:
                assert all("SHAP" in r["detail"] for r in evt.top_reasons_json)
                if evt.risk_level in ("Review", "Block"):
                    seen_dec = False
                    for r in evt.top_reasons_json:
                        if r["direction"] == "decreases_risk":
                            seen_dec = True
                        elif seen_dec:
                            raise AssertionError("increases_risk must rank before decreases_risk on flagged event")
            else:
                assert evt.ml_probability == 0.0
                assert evt.model_version == "rules-account_takeover-v1.0.0"
