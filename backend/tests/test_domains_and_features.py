"""Tests for all 5 domain plugins, train/live feature parity, and leakage prevention."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from ml.domains import domain_registry
from ml.domains.account_takeover import ATO_FEATURE_COLUMNS, AccountTakeoverFraudPlugin
from ml.domains.bank_transfer import (
    BANK_TRANSFER_FEATURE_COLUMNS,
    PAYSIM_BASE_EPOCH,
    BankTransferFraudPlugin,
)
from ml.domains.base import PriorEventRecord
from ml.domains.card import CARD_FEATURE_COLUMNS, CardFraudPlugin
from ml.domains.custom import CUSTOM_BASE_FEATURE_COLUMNS, CustomFraudPlugin
from ml.domains.ecommerce import ECOM_FEATURE_COLUMNS, EcommerceFraudPlugin
from ml.train import (
    compute_classification_metrics,
    train_custom_from_csv,
    tune_f1_threshold,
)


def test_all_five_builtin_domains_registered() -> None:
    visible_ids = set(domain_registry.list_ids())
    assert visible_ids == {"card", "bank_transfer", "account_takeover"}
    all_ids = set(domain_registry.list_ids(include_hidden=True))
    assert {"card", "bank_transfer", "ecommerce", "account_takeover", "custom"}.issubset(all_ids)

    card_meta = domain_registry.get("card").metadata
    assert card_meta.maturity == "production"
    assert card_meta.scoring_mode == "ml_plus_rules"
    assert card_meta.visible_in_ui is True

    bt_meta = domain_registry.get("bank_transfer").metadata
    assert bt_meta.maturity == "experimental"
    assert bt_meta.scoring_mode == "ml_plus_rules"
    assert bt_meta.display_name == "Bank Transfer (Experimental)"
    assert "upi" not in bt_meta.display_name.lower()
    assert "upi" not in bt_meta.entity_label.lower()
    assert bt_meta.visible_in_ui is True

    ato_meta = domain_registry.get("account_takeover").metadata
    assert ato_meta.maturity == "rules_only"
    assert ato_meta.scoring_mode == "rules_only"
    assert ato_meta.visible_in_ui is True

    assert domain_registry.get("ecommerce").metadata.visible_in_ui is False
    assert domain_registry.get("custom").metadata.visible_in_ui is False


def test_card_train_live_feature_parity_and_pii_exclusion() -> None:
    plugin = CardFraudPlugin()
    base = datetime(2026, 5, 1, 10, 0, 0, tzinfo=timezone.utc)
    raw_rows = [
        {
            "trans_date_trans_time": (base - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"),
            "cc_num": "4532015112830366",
            "category": "grocery_pos",
            "amt": 100.0,
            "lat": 41.8781,
            "long": -87.6298,
            "merch_lat": 41.8800,
            "merch_long": -87.6300,
            "dob": "1990-01-01",
            "first": "Alice",
            "last": "Smith",
            "street": "123 Main St",
            "gender": "F",
        },
        {
            "trans_date_trans_time": (base - timedelta(minutes=25)).strftime("%Y-%m-%d %H:%M:%S"),
            "cc_num": "4532015112830366",
            "category": "shopping_net",
            "amt": 300.0,
            "lat": 41.8781,
            "long": -87.6298,
            "merch_lat": 41.9000,
            "merch_long": -87.6500,
            "dob": "1990-01-01",
        },
        {
            "trans_date_trans_time": base.strftime("%Y-%m-%d %H:%M:%S"),
            "cc_num": "4532015112830366",
            "category": "shopping_net",
            "amt": 1200.0,
            "lat": 41.8781,
            "long": -87.6298,
            "merch_lat": 25.7617,
            "merch_long": -80.1918,
            "dob": "1990-01-01",
        },
    ]

    batch_df, _ = plugin.extract_batch_features(pd.DataFrame(raw_rows), fallback_avg_amount=50.0)
    assert list(batch_df.columns) == CARD_FEATURE_COLUMNS

    # Compute row 2 via live scoring path using strictly prior events
    prior = []
    for row in raw_rows[:2]:
        n_evt = plugin.validate_and_normalize(row)
        assert "cc_num" not in plugin.sanitize_raw_attributes(n_evt)
        prior.append(PriorEventRecord(event_time=n_evt.event_time, amount=n_evt.amount))

    live_evt = plugin.validate_and_normalize(raw_rows[2])
    live_features = plugin.extract_features(live_evt, prior, fallback_avg_amount=50.0)

    batch_last = batch_df.iloc[2].to_dict()
    for col in CARD_FEATURE_COLUMNS:
        if isinstance(live_features[col], (int, float)):
            assert live_features[col] == pytest.approx(float(batch_last[col]), rel=1e-5, abs=1e-5)
        else:
            assert live_features[col] == batch_last[col]

    # Ensure no PII ever leaks into features
    for forbidden in ("cc_num", "first", "last", "street", "gender", "trans_num"):
        assert forbidden not in live_features

    rules = plugin.evaluate_rules(live_evt, live_features)
    rule_ids = {r.rule_id for r in rules}
    assert "amount_spike_vs_avg" in rule_ids
    assert "geo_distance_anomaly" in rule_ids


def test_bank_transfer_train_live_parity_and_no_post_balance_leakage() -> None:
    plugin = BankTransferFraudPlugin()
    df = pd.DataFrame(
        [
            {
                "step": 10,
                "type": "PAYMENT",
                "amount": 200.0,
                "nameOrig": "C100",
                "oldbalanceOrg": 5000.0,
                "newbalanceOrig": 4800.0,
                "nameDest": "M900",
                "oldbalanceDest": 0.0,
                "newbalanceDest": 0.0,
            },
            {
                "step": 12,
                "type": "TRANSFER",
                "amount": 4800.0,
                "nameOrig": "C100",
                "oldbalanceOrg": 4800.0,
                "newbalanceOrig": 0.0,
                "nameDest": "C777",
                "oldbalanceDest": 100.0,
                "newbalanceDest": 0.0,
            },
        ]
    )
    batch_df = plugin.extract_batch_features(df)
    assert list(batch_df.columns) == BANK_TRANSFER_FEATURE_COLUMNS
    for removed_col in (
        "newbalanceOrig",
        "newbalanceDest",
        "tx_count_1h",
        "spend_1h",
        "tx_count_24h",
        "spend_24h",
        "amt_to_avg_ratio",
    ):
        assert removed_col not in batch_df.columns

    evt0 = plugin.validate_and_normalize(df.iloc[0].to_dict())
    evt1 = plugin.validate_and_normalize(df.iloc[1].to_dict())
    live_feats = plugin.extract_features(
        evt1,
        [PriorEventRecord(event_time=evt0.event_time, amount=evt0.amount)],
    )
    batch_last = batch_df.iloc[1].to_dict()
    for col in BANK_TRANSFER_FEATURE_COLUMNS:
        if isinstance(live_feats[col], (int, float)):
            assert live_feats[col] == pytest.approx(float(batch_last[col]), rel=1e-5, abs=1e-5)
        else:
            assert live_feats[col] == batch_last[col]

    rules = plugin.evaluate_rules(evt1, live_feats)
    assert any(r.rule_id == "full_account_drain" for r in rules)


def test_ecommerce_and_ato_train_live_parity() -> None:
    ecom = EcommerceFraudPlugin()
    edf = pd.DataFrame(
        [
            {
                "Customer ID": "C-1",
                "Transaction Date": "2026-03-01 10:00:00",
                "Transaction Amount": 100.0,
                "Quantity": 1,
                "Payment Method": "credit card",
                "Product Category": "electronics",
                "Device Used": "desktop",
                "Customer Age": 30,
                "Account Age Days": 5,
                "Shipping Address": "123 Main St",
                "Billing Address": "123 Main St",
            },
            {
                "Customer ID": "C-1",
                "Transaction Date": "2026-03-01 23:30:00",
                "Transaction Amount": 600.0,
                "Quantity": 2,
                "Payment Method": "credit card",
                "Product Category": "electronics",
                "Device Used": "mobile",
                "Customer Age": 30,
                "Account Age Days": 5,
                "Shipping Address": "999 Warehouse Rd",
                "Billing Address": "123 Main St",
            },
        ]
    )
    ebatch, _ = ecom.extract_batch_features(edf, fallback_avg_amount=100.0)
    assert list(ebatch.columns) == ECOM_FEATURE_COLUMNS
    e0 = ecom.validate_and_normalize(edf.iloc[0].to_dict())
    e1 = ecom.validate_and_normalize(edf.iloc[1].to_dict())
    elive = ecom.extract_features(
        e1, [PriorEventRecord(event_time=e0.event_time, amount=e0.amount)], fallback_avg_amount=100.0
    )
    for col in ECOM_FEATURE_COLUMNS:
        assert elive[col] == pytest.approx(ebatch.iloc[1][col], rel=1e-5) if isinstance(elive[col], (int, float)) else elive[col] == ebatch.iloc[1][col]

    ato = AccountTakeoverFraudPlugin()
    adf = pd.DataFrame(
        [
            {
                "user_id": "U-9",
                "timestamp": "2026-04-01 09:00:00",
                "country": "India",
                "device_type": "Desktop",
                "operating_system": "Windows",
                "browser": "Chrome",
                "login_success": 1,
                "failed_attempts": 0,
                "vpn_used": 0,
                "new_device": 0,
                "risk_score": 99,
            },
            {
                "user_id": "U-9",
                "timestamp": "2026-04-01 09:20:00",
                "country": "Germany",
                "device_type": "Mobile",
                "operating_system": "Linux",
                "browser": "Firefox",
                "login_success": 1,
                "failed_attempts": 5,
                "vpn_used": 1,
                "new_device": 1,
                "risk_score": 99,
            },
        ]
    )
    abatch, _ = ato.extract_batch_features(adf)
    assert list(abatch.columns) == ATO_FEATURE_COLUMNS
    assert "risk_score" not in abatch.columns
    a0 = ato.validate_and_normalize(adf.iloc[0].to_dict())
    a1 = ato.validate_and_normalize(adf.iloc[1].to_dict())
    alive = ato.extract_features(
        a1,
        [PriorEventRecord(event_time=a0.event_time, amount=None, location=a0.location)],
    )
    assert alive["country_changed_since_last"] == 1
    for col in ATO_FEATURE_COLUMNS:
        assert alive[col] == pytest.approx(abatch.iloc[1][col], rel=1e-5) if isinstance(alive[col], (int, float)) else alive[col] == abatch.iloc[1][col]


def test_custom_domain_batch_and_live_parity() -> None:
    custom = CustomFraudPlugin()
    df = pd.DataFrame(
        [
            {"acct": "A1", "ts": "2026-02-01 10:00:00", "val": 100.0, "chan": "web", "loc": "UK"},
            {"acct": "A1", "ts": "2026-02-01 10:30:00", "val": 900.0, "chan": "app", "loc": "FR"},
        ]
    )
    mapping = {
        "entity_id": "acct",
        "event_time": "ts",
        "amount": "val",
        "channel": "chan",
        "location": "loc",
    }
    batch_df, _ = custom.extract_batch_features(df, column_mapping=mapping, fallback_avg_amount=50.0)
    assert list(batch_df.columns) == CUSTOM_BASE_FEATURE_COLUMNS

    c0 = custom.validate_and_normalize(
        {"entity_id": "A1", "event_time": "2026-02-01 10:00:00", "amount": 100.0, "channel": "web", "location": "UK"}
    )
    c1 = custom.validate_and_normalize(
        {"entity_id": "A1", "event_time": "2026-02-01 10:30:00", "amount": 900.0, "channel": "app", "location": "FR"}
    )
    clive = custom.extract_features(
        c1, [PriorEventRecord(event_time=c0.event_time, amount=c0.amount)], fallback_avg_amount=50.0
    )
    for col in CUSTOM_BASE_FEATURE_COLUMNS:
        assert clive[col] == pytest.approx(batch_df.iloc[1][col], rel=1e-5) if isinstance(clive[col], (int, float)) else clive[col] == batch_df.iloc[1][col]


def test_metrics_and_threshold_tuning_helpers() -> None:
    import numpy as np

    y_true = np.array([0, 0, 0, 1, 1, 0, 1, 0])
    y_prob = np.array([0.05, 0.12, 0.22, 0.81, 0.91, 0.30, 0.65, 0.10])
    tuned = tune_f1_threshold(y_true, y_prob)
    assert 0.15 <= tuned <= 0.85
    metrics = compute_classification_metrics(y_true, y_prob, threshold=tuned)
    assert metrics["f1"] == 1.0
    assert metrics["pr_auc"] == 1.0
    assert metrics["confusion_matrix"] == {"tn": 5, "fp": 0, "fn": 0, "tp": 3}


def test_custom_training_artifact_and_scoring_integration(tmp_path, monkeypatch) -> None:
    import ml.train as train_mod
    from sqlalchemy.orm import sessionmaker
    from backend.app.database import build_engine, init_db
    from backend.app.models import ModelRun, SystemSetting
    from backend.app.services.scoring import ScoringService

    monkeypatch.setattr(train_mod, "ARTIFACTS_DIR", tmp_path / "artifacts")
    csv_path = tmp_path / "custom_train.csv"
    rows = ["entity,ts,amt,chan,loc,is_fraud"]
    base = datetime(2026, 6, 1, 8, 0, 0, tzinfo=timezone.utc)
    for i in range(80):
        is_f = 1 if (i % 7 == 0) else 0
        amt = 1800.0 + i if is_f else 45.0 + (i % 20)
        chan = "crypto" if is_f else "card"
        ts = (base + timedelta(minutes=15 * i)).strftime("%Y-%m-%d %H:%M:%S")
        rows.append(f"E{i % 15},{ts},{amt},{chan},US,{is_f}")
    csv_path.write_text("\n".join(rows), encoding="utf-8")

    meta = train_custom_from_csv(
        csv_path=csv_path,
        column_mapping={
            "entity_id": "entity",
            "event_time": "ts",
            "amount": "amt",
            "channel": "chan",
            "location": "loc",
        },
        target_col="is_fraud",
    )
    assert meta["fraud_domain"] == "custom"
    assert (tmp_path / "artifacts" / "custom" / "model.joblib").exists()

    eng = build_engine(f"sqlite:///{(tmp_path / 'int.db').as_posix()}")
    init_db(eng)
    S = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    with S() as db:
        db.add(
            ModelRun(
                fraud_domain="custom",
                version=meta["version"],
                algorithm=meta["algorithm"],
                is_active=True,
                artifact_path=str(tmp_path / "artifacts" / "custom" / "model.joblib"),
                val_metrics_json=meta["val_metrics"],
                test_metrics_json=meta["test_metrics"],
            )
        )
        db.add(
            SystemSetting(
                fraud_domain="custom",
                review_threshold=0.35,
                block_threshold=0.75,
                rule_weight=0.20,
                active_model_version=meta["version"],
            )
        )
        db.commit()

        scorer = ScoringService()
        scored = scorer.score_event(
            db=db,
            fraud_domain="custom",
            raw_payload={
                "entity_id": "E0",
                "event_time": "2026-06-05T12:00:00Z",
                "amount": 2500.0,
                "channel": "crypto",
                "location": "US",
            },
            source="manual",
        )
        assert scored.model_version == meta["version"]
        assert 0.0 <= scored.fraud_probability <= 1.0
        assert scored.risk_level in ("Legitimate", "Review", "Block")
        assert 1 <= len(scored.top_reasons_json) <= 3


def test_two_threshold_validation_tuning_and_money_impact() -> None:
    import numpy as np
    from ml.evaluation import compute_money_impact, tune_two_thresholds_on_validation

    # Validation synthetic data: 100 events over 10 days (85 legit, 15 fraud)
    y_val = np.array([0] * 85 + [1] * 15, dtype=int)
    y_prob = np.concatenate(
        [
            np.linspace(0.01, 0.22, 82),
            np.array([0.42, 0.55, 0.72]),  # 3 legit FPs (only 1 above 0.70, 0 above 0.80)
            np.array([0.28, 0.45, 0.62]),  # 3 medium-score frauds -> caught by Review
            np.linspace(0.81, 0.98, 12),   # 12 high-score frauds -> caught by Block
        ]
    )
    amounts = np.concatenate([np.full(85, 50.0), np.full(15, 500.0)])

    report = tune_two_thresholds_on_validation(
        y_val=y_val,
        y_val_prob=y_prob,
        duration_days=10.0,
        target_block_precision=0.85,
        target_review_recall=0.90,
    )
    assert report["review_threshold"] < report["block_threshold"]
    assert report["block_threshold"] >= 0.75
    assert report["block_tier"]["precision"] >= 0.85
    assert report["flagged_tier"]["recall"] >= 0.90
    assert report["block_tier"]["daily_alert_volume"] == pytest.approx(
        report["block_tier"]["alerts_total"] / 10.0, rel=1e-3
    )
    assert report["flagged_tier"]["daily_alert_volume"] == pytest.approx(
        report["flagged_tier"]["alerts_total"] / 10.0, rel=1e-3
    )

    money = compute_money_impact(
        y_val,
        y_prob,
        amounts,
        t_review=report["review_threshold"],
        t_block=report["block_threshold"],
    )
    assert money["total_fraud_value"] == 15 * 500.0
    assert money["fraud_value_caught_flagged_share"] >= 0.90
    assert money["genuine_value_wrongly_flagged_total"] >= 0.0


def test_probability_calibration_improves_brier_and_80pct_bucket() -> None:
    import numpy as np
    from ml.evaluation import compute_calibration_report, fit_best_calibrator

    rng = np.random.default_rng(42)
    n = 1200
    true_prob = np.clip(rng.beta(1.5, 4.0, size=n), 0.02, 0.98)
    y = rng.binomial(1, true_prob).astype(int)
    # Overconfident raw probability distortion: p^0.45 pushes moderate risks near 0.8+
    raw_prob = np.clip(true_prob ** 0.45, 0.001, 0.999)

    calibrator, report = fit_best_calibrator(
        y_cal_fit=y[:600],
        raw_prob_fit=raw_prob[:600],
        y_cal_eval=y[600:],
        raw_prob_eval=raw_prob[600:],
    )
    assert calibrator.method in {"isotonic", "sigmoid"}
    uncal_brier = report["validation_eval_comparison"]["uncalibrated"]["brier_score"]
    cal_brier = report["validation_eval_comparison"][calibrator.method]["brier_score"]
    assert cal_brier < uncal_brier

    # Construct explicitly calibrated probs where ~80% confidence band has ~80% empirical fraud
    y_band = np.array([1] * 80 + [0] * 20 + [0] * 90 + [1] * 10, dtype=int)
    p_band = np.array([0.80] * 100 + [0.10] * 100, dtype=float)
    band_report = compute_calibration_report(y_band, p_band, n_bins=10)
    assert band_report["near_80_bucket"]["count"] == 100
    assert band_report["near_80_bucket"]["mean_pred"] == pytest.approx(0.80, abs=1e-4)
    assert band_report["near_80_bucket"]["empirical_rate"] == pytest.approx(0.80, abs=1e-4)
    assert band_report["ece"] == pytest.approx(0.0, abs=1e-4)


def test_top3_shap_reasons_for_tree_models(tmp_path) -> None:
    import joblib
    import numpy as np
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    from xgboost import XGBClassifier

    from backend.app.services.scoring import JoblibDomainPredictor

    rng = np.random.default_rng(7)
    n = 160
    df = pd.DataFrame(
        {
            "amount": rng.uniform(10, 1500, size=n),
            "distance_km": rng.uniform(0, 800, size=n),
            "tx_count_1h": rng.integers(0, 8, size=n),
            "hour": rng.integers(0, 24, size=n),
            "category": rng.choice(["grocery_pos", "shopping_net", "travel"], size=n),
        }
    )
    y = ((df["amount"] > 800) | (df["distance_km"] > 500) | (df["category"] == "shopping_net")).astype(int).to_numpy()

    num_cols = ["amount", "distance_km", "tx_count_1h", "hour"]
    cat_cols = ["category"]

    for name, clf in [
        ("xgb", XGBClassifier(n_estimators=20, max_depth=3, random_state=42, eval_metric="logloss")),
        ("rf", RandomForestClassifier(n_estimators=20, max_depth=4, random_state=42)),
    ]:
        prep = ColumnTransformer(
            transformers=[
                ("num", StandardScaler(), num_cols),
                ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
            ]
        )
        pipe = Pipeline([("prep", prep), ("clf", clf)])
        pipe.fit(df, y)
        bundle_path = tmp_path / f"{name}_model.joblib"
        joblib.dump(
            {
                "version": f"test-{name}-v1",
                "pipeline": pipe,
                "calibrator": None,
                "feature_columns": num_cols + cat_cols,
                "feature_importances": {},
                "baseline_means": {"amount": 300.0},
                "fallback_avg_amount": 100.0,
            },
            bundle_path,
        )
        predictor = JoblibDomainPredictor(bundle_path, version=f"test-{name}-v1")
        prob, reasons = predictor.predict_proba_and_reasons(
            {"amount": 1400.0, "distance_km": 750.0, "tx_count_1h": 6, "hour": 2, "category": "shopping_net"}
        )
        assert 0.0 <= prob <= 1.0
        assert len(reasons) == 3
        assert reasons[0].impact >= reasons[1].impact >= reasons[2].impact
        assert all("SHAP" in r.detail for r in reasons)
        assert all(r.feature in set(num_cols + cat_cols) for r in reasons)


def test_account_takeover_rules_only_scoring(tmp_path) -> None:
    from sqlalchemy.orm import sessionmaker
    from backend.app.database import build_engine, init_db
    from backend.app.services.scoring import ScoringService

    eng = build_engine(f"sqlite:///{(tmp_path / 'ato_rules.db').as_posix()}")
    init_db(eng)
    TestingSession = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    scorer = ScoringService()  # Should succeed with NO ModelRun in DB because scoring_mode == 'rules_only'

    with TestingSession() as db:
        anomalous = scorer.score_event(
            db=db,
            fraud_domain="account_takeover",
            raw_payload={
                "user_id": "analyst@fintech.io",
                "timestamp": "2026-12-30T02:30:00Z",
                "country": "Germany",
                "device_type": "Desktop",
                "operating_system": "Linux",
                "browser": "Firefox",
                "login_success": 0,
                "failed_attempts": 5,
                "vpn_used": 1,
                "new_device": 1,
            },
            source="manual",
        )
        assert anomalous.model_version == "rules-account_takeover-v1.0.0"
        assert anomalous.ml_probability == 0.0
        assert anomalous.rule_score >= 0.55
        assert anomalous.fraud_probability == pytest.approx(anomalous.rule_score, abs=1e-6)
        assert anomalous.risk_level == "Block"
        assert 1 <= len(anomalous.top_reasons_json) <= 3
        assert all(r["source"] == "rule" for r in anomalous.top_reasons_json)

        clean = scorer.score_event(
            db=db,
            fraud_domain="account_takeover",
            raw_payload={
                "user_id": "normal.user@fintech.io",
                "timestamp": "2026-12-30T14:00:00Z",
                "country": "United States",
                "device_type": "Desktop",
                "operating_system": "Windows",
                "browser": "Chrome",
                "login_success": 1,
                "failed_attempts": 0,
                "vpn_used": 0,
                "new_device": 0,
            },
            source="manual",
        )
        assert clean.ml_probability == 0.0
        assert clean.rule_score == 0.0
        assert clean.risk_level == "Legitimate"
        assert clean.top_reasons_json[0]["feature"] == "rules_baseline_pass"

        # Solo VPN usage must score below Review (0.15 < 0.25) and stay Legitimate
        vpn_only = scorer.score_event(
            db=db,
            fraud_domain="account_takeover",
            raw_payload={
                "user_id": "remote.worker@fintech.io",
                "timestamp": "2026-12-30T14:30:00Z",
                "country": "United States",
                "device_type": "Desktop",
                "operating_system": "Windows",
                "browser": "Chrome",
                "login_success": 1,
                "failed_attempts": 0,
                "vpn_used": 1,
                "new_device": 0,
            },
            source="manual",
        )
        assert vpn_only.ml_probability == 0.0
        assert vpn_only.rule_score == 0.15
        assert vpn_only.risk_level == "Legitimate"


def test_flagged_transaction_lists_risk_raising_reasons_first(tmp_path) -> None:
    from sqlalchemy.orm import sessionmaker
    from backend.app.database import build_engine, init_db
    from backend.app.models import SystemSetting
    from backend.app.services.scoring import ScoringService
    from ml.domains.base import ReasonItem

    class _MixedDirectionPredictor:
        version = "mixed-dir-v1"
        fallback_avg_amount = None

        def predict_proba_with_all_reasons(self, features):
            return (
                0.85,
                [
                    ReasonItem(
                        source="model",
                        feature="spend_24h",
                        label="Spend 24H",
                        impact=2.40,
                        direction="decreases_risk",
                        detail="spend_24h=$0.00 (SHAP -2.400)",
                    ),
                    ReasonItem(
                        source="model",
                        feature="amount",
                        label="Amount",
                        impact=1.90,
                        direction="increases_risk",
                        detail="amount=$950.00 (SHAP +1.900)",
                    ),
                    ReasonItem(
                        source="model",
                        feature="distance_km",
                        label="Distance Km",
                        impact=1.20,
                        direction="increases_risk",
                        detail="distance_km=420.0 km (SHAP +1.200)",
                    ),
                    ReasonItem(
                        source="model",
                        feature="is_night",
                        label="Is Night",
                        impact=0.80,
                        direction="increases_risk",
                        detail="is_night=1 (SHAP +0.800)",
                    ),
                ],
            )

        def predict_proba_and_reasons(self, features):
            p, rs = self.predict_proba_with_all_reasons(features)
            return p, rs[:3]

    eng = build_engine(f"sqlite:///{(tmp_path / 'flagged_order.db').as_posix()}")
    init_db(eng)
    S = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    scorer = ScoringService(predictor_resolver=lambda _db, _dom: _MixedDirectionPredictor())

    with S() as db:
        db.add(
            SystemSetting(
                fraud_domain="card",
                review_threshold=0.30,
                block_threshold=0.75,
                rule_weight=0.0,
                active_model_version="mixed-dir-v1",
            )
        )
        db.commit()
        evt = scorer.score_event(
            db=db,
            fraud_domain="card",
            raw_payload={
                "cc_num": "4532015112830366",
                "trans_date_trans_time": "2026-12-30T02:14:00Z",
                "amt": 950.0,
                "category": "shopping_net",
            },
            source="manual",
        )
        assert evt.risk_level == "Block"
        assert len(evt.top_reasons_json) == 3
        assert all(r["direction"] == "increases_risk" for r in evt.top_reasons_json)
        assert [r["feature"] for r in evt.top_reasons_json] == ["amount", "distance_km", "is_night"]
