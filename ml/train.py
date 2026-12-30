"""Multi-domain ML training, validation calibration, two-threshold tuning, and evaluation."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from ml.domains.bank_transfer import (
    BANK_TRANSFER_FEATURE_COLUMNS,
    PAYSIM_BASE_EPOCH,
    BankTransferFraudPlugin,
)
from ml.domains.card import CARD_FEATURE_COLUMNS, CardFraudPlugin
from ml.domains.custom import CustomFraudPlugin
from ml.domains.ecommerce import ECOM_FEATURE_COLUMNS, EcommerceFraudPlugin
from ml.evaluation import (
    compute_calibration_report,
    compute_money_impact,
    evaluate_two_thresholds,
    fit_best_calibrator,
    summarize_card_errors,
    tune_two_thresholds_on_validation,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS_DIR = PROJECT_ROOT / "ml" / "artifacts"


def _safe_rel_path(path: Path) -> str:
    try:
        return path.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def compute_classification_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Compute precision, recall, F1, PR-AUC, ROC-AUC, and confusion matrix at threshold."""
    from sklearn.metrics import confusion_matrix, precision_score, recall_score

    y_pred = (y_prob >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    pr_auc = float(average_precision_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0
    roc_auc = float(roc_auc_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0
    return {
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "pr_auc": round(pr_auc, 4),
        "roc_auc": round(roc_auc, 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def tune_f1_threshold(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    """Select decision threshold maximizing F1 on validation probabilities."""
    best_t = 0.5
    best_f1 = -1.0
    for t in np.linspace(0.15, 0.85, 15):
        score = float(f1_score(y_true, (y_prob >= t).astype(int), zero_division=0))
        if score > best_f1:
            best_f1 = score
            best_t = float(t)
    return round(best_t, 2)


def build_preprocessor(
    numeric_cols: list[str],
    categorical_cols: list[str],
) -> ColumnTransformer:
    """Build numeric + categorical sklearn preprocessing pipeline."""
    transformers: list[tuple[str, Any, list[str]]] = []
    if numeric_cols:
        transformers.append(
            (
                "num",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="median")),
                        ("scaler", StandardScaler()),
                    ]
                ),
                numeric_cols,
            )
        )
    if categorical_cols:
        transformers.append(
            (
                "cat",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("ohe", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                categorical_cols,
            )
        )
    return ColumnTransformer(transformers=transformers, remainder="drop")


def extract_aggregated_importances(
    pipeline: Pipeline,
    numeric_cols: list[str],
    categorical_cols: list[str],
) -> list[dict[str, Any]]:
    """Map transformed OHE/scaled feature weights back to original input feature names."""
    prep: ColumnTransformer = pipeline.named_steps["prep"]
    clf = pipeline.named_steps["clf"]
    transformed_names = list(prep.get_feature_names_out())

    is_tree_importances = hasattr(clf, "feature_importances_")
    if is_tree_importances:
        raw_weights = np.asarray(clf.feature_importances_, dtype=float)
    elif hasattr(clf, "coef_"):
        raw_weights = np.abs(np.asarray(clf.coef_[0], dtype=float))
    else:
        raw_weights = np.ones(len(transformed_names), dtype=float)

    grouped_slices: dict[str, list[float]] = {col: [] for col in [*numeric_cols, *categorical_cols]}
    for feat_name, weight in zip(transformed_names, raw_weights):
        if feat_name.startswith("num__"):
            orig = feat_name[5:]
            grouped_slices.setdefault(orig, []).append(float(weight))
        elif feat_name.startswith("cat__"):
            rem = feat_name[5:]
            matched = next(
                (col for col in sorted(categorical_cols, key=len, reverse=True) if rem.startswith(f"{col}_")),
                rem,
            )
            grouped_slices.setdefault(matched, []).append(float(weight))

    grouped: dict[str, float] = {}
    for col, vals in grouped_slices.items():
        if not vals:
            grouped[col] = 0.0
        elif is_tree_importances:
            grouped[col] = sum(vals)
        else:
            grouped[col] = float(np.sqrt(np.mean(np.square(vals))))

    total = sum(grouped.values()) or 1.0
    items = [
        {"feature": col, "importance": round(val / total, 4)}
        for col, val in grouped.items()
    ]
    items.sort(key=lambda x: x["importance"], reverse=True)
    return items


def _build_candidates(n_train: int, n_pos: int) -> list[tuple[str, str, Any]]:
    scale_pos = float((n_train - n_pos) / max(n_pos, 1))
    rf_max_samples = min(200_000, n_train)
    return [
        (
            "logistic_regression",
            "Logistic Regression (C=0.5)",
            LogisticRegression(C=0.5, max_iter=400, class_weight="balanced", solver="lbfgs"),
        ),
        (
            "logistic_regression",
            "Logistic Regression (C=2.0)",
            LogisticRegression(C=2.0, max_iter=400, class_weight="balanced", solver="lbfgs"),
        ),
        (
            "random_forest",
            "Random Forest (depth=12)",
            RandomForestClassifier(
                n_estimators=120,
                max_depth=12,
                min_samples_leaf=5,
                max_samples=rf_max_samples,
                class_weight="balanced_subsample",
                random_state=42,
                n_jobs=-1,
            ),
        ),
        (
            "random_forest",
            "Random Forest (depth=16)",
            RandomForestClassifier(
                n_estimators=120,
                max_depth=16,
                min_samples_leaf=3,
                max_samples=rf_max_samples,
                class_weight="balanced_subsample",
                random_state=42,
                n_jobs=-1,
            ),
        ),
        (
            "xgboost",
            "XGBoost (depth=5, lr=0.08)",
            XGBClassifier(
                n_estimators=220,
                max_depth=5,
                learning_rate=0.08,
                subsample=0.85,
                colsample_bytree=0.85,
                scale_pos_weight=scale_pos,
                tree_method="hist",
                eval_metric="aucpr",
                random_state=42,
                n_jobs=-1,
            ),
        ),
        (
            "xgboost",
            "XGBoost (depth=7, lr=0.06)",
            XGBClassifier(
                n_estimators=240,
                max_depth=7,
                learning_rate=0.06,
                subsample=0.85,
                colsample_bytree=0.85,
                scale_pos_weight=scale_pos,
                tree_method="hist",
                eval_metric="aucpr",
                random_state=42,
                n_jobs=-1,
            ),
        ),
    ]


def train_and_select_model(
    domain_id: str,
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    X_val: pd.DataFrame,
    y_val: np.ndarray,
    val_times: pd.Series | None,
    X_test: pd.DataFrame,
    y_test: np.ndarray,
    test_times: pd.Series | None,
    numeric_cols: list[str],
    categorical_cols: list[str],
    fallback_avg_amount: float,
    replay_df: pd.DataFrame,
    target_block_precision: float = 0.85,
    target_review_recall: float = 0.90,
    fixed_review_threshold: float | None = None,
    fixed_block_threshold: float | None = None,
    compute_error_summary: bool = False,
    extra_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare LR, RF, XGB on validation; calibrate & tune two thresholds on validation; evaluate test ONCE."""
    # Chronologically split validation into val_fit (model selection + calibrator fit) & val_eval (threshold + calibration check)
    val_split_idx = max(1, len(X_val) // 2)
    X_val_fit, y_val_fit = X_val.iloc[:val_split_idx], y_val[:val_split_idx]
    X_val_eval, y_val_eval = X_val.iloc[val_split_idx:], y_val[val_split_idx:]

    if val_times is not None and len(val_times) >= 2:
        val_eval_times = val_times.iloc[val_split_idx:]
        val_eval_days = max(
            1e-3,
            (val_eval_times.iloc[-1] - val_eval_times.iloc[0]).total_seconds() / 86400.0,
        )
    else:
        val_eval_days = 1.0

    if test_times is not None and len(test_times) >= 2:
        test_days = max(
            1e-3,
            (test_times.iloc[-1] - test_times.iloc[0]).total_seconds() / 86400.0,
        )
    else:
        test_days = 1.0

    candidates = _build_candidates(len(X_train), int(y_train.sum()))
    best_per_algo: dict[str, dict[str, Any]] = {}
    best_overall: dict[str, Any] | None = None

    for algo_key, label, estimator in candidates:
        print(f"  [{domain_id}] Fitting {label} on {len(X_train):,} rows...", flush=True)
        pipe = Pipeline(
            steps=[
                ("prep", build_preprocessor(numeric_cols, categorical_cols)),
                ("clf", estimator),
            ]
        )
        pipe.fit(X_train, y_train)
        val_fit_prob = pipe.predict_proba(X_val_fit)[:, 1]
        tuned_t = tune_f1_threshold(y_val_fit, val_fit_prob)
        val_metrics = compute_classification_metrics(y_val_fit, val_fit_prob, threshold=tuned_t)
        print(
            f"    -> Val-Fit PR-AUC={val_metrics['pr_auc']:.4f}, F1={val_metrics['f1']:.4f} "
            f"(P={val_metrics['precision']:.4f}, R={val_metrics['recall']:.4f}, t={tuned_t})",
            flush=True,
        )

        record = {
            "algorithm": algo_key,
            "label": label,
            "pipeline": pipe,
            "val_fit_prob": val_fit_prob,
            "tuned_threshold": tuned_t,
            "val_metrics": val_metrics,
        }
        prev_algo = best_per_algo.get(algo_key)
        if prev_algo is None or (
            val_metrics["pr_auc"],
            val_metrics["f1"],
        ) > (
            prev_algo["val_metrics"]["pr_auc"],
            prev_algo["val_metrics"]["f1"],
        ):
            best_per_algo[algo_key] = record

        if best_overall is None or (
            val_metrics["pr_auc"],
            val_metrics["f1"],
        ) > (
            best_overall["val_metrics"]["pr_auc"],
            best_overall["val_metrics"]["f1"],
        ):
            best_overall = record

    assert best_overall is not None
    winner_pipe: Pipeline = best_overall["pipeline"]

    # 1. Calibrate on val_fit and check calibration on val_eval (no test leakage!)
    raw_val_fit_prob = best_overall["val_fit_prob"]
    raw_val_eval_prob = winner_pipe.predict_proba(X_val_eval)[:, 1]
    calibrator, val_cal_report = fit_best_calibrator(
        y_val_fit,
        raw_val_fit_prob,
        y_val_eval,
        raw_val_eval_prob,
    )
    cal_val_eval_prob = calibrator.transform(raw_val_eval_prob)
    print(
        f"  [{domain_id}] Calibration selected='{calibrator.method}' | "
        f"Val-Eval Brier: {val_cal_report['validation_eval_comparison']['uncalibrated']['brier_score']:.6f} -> "
        f"{val_cal_report['validation_eval_comparison'][calibrator.method]['brier_score']:.6f}, "
        f"ECE: {val_cal_report['validation_eval_comparison'][calibrator.method]['ece']:.6f}",
        flush=True,
    )

    # 2. Tune Review & Block thresholds strictly on calibrated val_eval (or evaluate fixed validation-approved policy)
    if fixed_review_threshold is not None and fixed_block_threshold is not None:
        val_thresholds_report = evaluate_two_thresholds(
            y_val_eval,
            cal_val_eval_prob,
            t_review=fixed_review_threshold,
            t_block=fixed_block_threshold,
            duration_days=val_eval_days,
        )
    else:
        val_thresholds_report = tune_two_thresholds_on_validation(
            y_val_eval,
            cal_val_eval_prob,
            duration_days=val_eval_days,
            target_block_precision=target_block_precision,
            target_review_recall=target_review_recall,
        )
    t_review = val_thresholds_report["review_threshold"]
    t_block = val_thresholds_report["block_threshold"]

    val_amounts = (
        X_val_eval["amount"].to_numpy(dtype=float)
        if "amount" in X_val_eval.columns
        else np.zeros(len(X_val_eval), dtype=float)
    )
    val_money_impact = compute_money_impact(
        y_val_eval, cal_val_eval_prob, val_amounts, t_review, t_block
    )
    print(
        f"  [{domain_id}] Val-Eval Thresholds: Review>={t_review:.2f} (R={val_thresholds_report['flagged_tier']['recall']:.4f}, "
        f"P={val_thresholds_report['flagged_tier']['precision']:.4f}, {val_thresholds_report['flagged_tier']['daily_alert_volume']}/day) | "
        f"Block>={t_block:.2f} (R={val_thresholds_report['block_tier']['recall']:.4f}, "
        f"P={val_thresholds_report['block_tier']['precision']:.4f}, {val_thresholds_report['block_tier']['daily_alert_volume']}/day)",
        flush=True,
    )

    # 3. Single holdout test evaluation using the frozen model, calibrator & validation-selected thresholds
    raw_test_prob = winner_pipe.predict_proba(X_test)[:, 1]
    cal_test_prob = calibrator.transform(raw_test_prob)

    test_thresholds_report = evaluate_two_thresholds(
        y_test, cal_test_prob, t_review, t_block, duration_days=test_days
    )
    test_uncal_report = compute_calibration_report(y_test, raw_test_prob)
    test_cal_report = compute_calibration_report(y_test, cal_test_prob)

    test_amounts = (
        X_test["amount"].to_numpy(dtype=float)
        if "amount" in X_test.columns
        else np.zeros(len(X_test), dtype=float)
    )
    test_money_impact = compute_money_impact(
        y_test, cal_test_prob, test_amounts, t_review, t_block
    )
    error_analysis = (
        summarize_card_errors(X_test, y_test, cal_test_prob, t_review, t_block)
        if compute_error_summary
        else {}
    )

    # Keep top-level test_metrics summary aligned with Block / Flagged metrics for UI compatibility
    test_summary_metrics = {
        "threshold": t_block,
        "review_threshold": t_review,
        "block_threshold": t_block,
        "precision": test_thresholds_report["block_tier"]["precision"],
        "recall": test_thresholds_report["block_tier"]["recall"],
        "f1": test_thresholds_report["block_tier"]["f1"],
        "pr_auc": test_thresholds_report["pr_auc"],
        "roc_auc": test_thresholds_report["roc_auc"],
        "confusion_matrix": test_thresholds_report["block_tier"]["confusion_matrix"],
        "flagged_tier": test_thresholds_report["flagged_tier"],
        "block_tier": test_thresholds_report["block_tier"],
        "review_only_band": test_thresholds_report["review_only_band"],
        "duration_days": test_thresholds_report["duration_days"],
    }

    print(
        f"  [{domain_id}] TEST (evaluated ONCE): PR-AUC={test_summary_metrics['pr_auc']:.4f}, "
        f"Block P={test_thresholds_report['block_tier']['precision']:.4f}/R={test_thresholds_report['block_tier']['recall']:.4f}, "
        f"Flagged R={test_thresholds_report['flagged_tier']['recall']:.4f}, "
        f"FraudValueCaught={test_money_impact['fraud_value_caught_flagged_share']:.2%}",
        flush=True,
    )

    comparison = [
        {
            "algorithm": item["algorithm"],
            "label": item["label"],
            "is_winner": item["algorithm"] == best_overall["algorithm"],
            **item["val_metrics"],
        }
        for item in best_per_algo.values()
    ]
    comparison.sort(key=lambda x: x["pr_auc"], reverse=True)

    feature_columns = [*numeric_cols, *categorical_cols]
    importances = extract_aggregated_importances(winner_pipe, numeric_cols, categorical_cols)
    baseline_means = {
        col: round(float(pd.to_numeric(X_train[col], errors="coerce").mean()), 4)
        for col in numeric_cols
    }

    domain_dir = ARTIFACTS_DIR / domain_id
    domain_dir.mkdir(parents=True, exist_ok=True)
    version = f"{domain_id}-{best_overall['algorithm'][:3]}-v2.0.0"
    artifact_path = domain_dir / "model.joblib"
    replay_path = domain_dir / "replay_sample.csv"
    metrics_path = domain_dir / "metrics.json"

    bundle = {
        "version": version,
        "fraud_domain": domain_id,
        "algorithm": best_overall["algorithm"],
        "pipeline": winner_pipe,
        "calibrator": calibrator,
        "feature_columns": feature_columns,
        "feature_importances": {item["feature"]: item["importance"] for item in importances},
        "baseline_means": baseline_means,
        "fallback_avg_amount": round(float(fallback_avg_amount), 4),
        "recommended_review_threshold": t_review,
        "recommended_block_threshold": t_block,
    }
    joblib.dump(bundle, artifact_path, compress=3)
    replay_df.to_csv(replay_path, index=False)

    metadata_payload = {
        "fraud_domain": domain_id,
        "version": version,
        "algorithm": best_overall["algorithm"],
        "winner_label": best_overall["label"],
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "train_rows": int(len(X_train)),
        "val_rows": int(len(X_val)),
        "val_fit_rows": int(len(X_val_fit)),
        "val_eval_rows": int(len(X_val_eval)),
        "test_rows": int(len(X_test)),
        "train_fraud_rate": round(float(y_train.mean()), 6),
        "val_fraud_rate": round(float(y_val.mean()), 6),
        "test_fraud_rate": round(float(y_test.mean()), 6),
        "recommended_review_threshold": t_review,
        "recommended_block_threshold": t_block,
        "val_metrics": best_overall["val_metrics"],
        "val_thresholds": val_thresholds_report,
        "val_calibration": val_cal_report,
        "val_money_impact": val_money_impact,
        "test_metrics": test_summary_metrics,
        "test_calibration": {
            "method": calibrator.method,
            "uncalibrated": test_uncal_report,
            "calibrated": test_cal_report,
        },
        "test_money_impact": test_money_impact,
        "error_analysis": error_analysis,
        "comparison": comparison,
        "feature_importance": importances,
        "fallback_avg_amount": round(float(fallback_avg_amount), 4),
        "artifact_path": _safe_rel_path(artifact_path),
        "replay_path": _safe_rel_path(replay_path),
        "config": extra_config or {},
    }
    metrics_path.write_text(json.dumps(metadata_payload, indent=2), encoding="utf-8")
    return metadata_payload


def _build_replay_sample(df: pd.DataFrame, target_col: str, limit: int = 2000) -> pd.DataFrame:
    """Create a chronologically ordered holdout replay slice preserving fraud examples."""
    if len(df) <= limit:
        return df.copy()
    fraud = df[df[target_col] == 1]
    legit = df[df[target_col] == 0]
    n_fraud = min(len(fraud), max(100, limit // 5))
    n_legit = limit - n_fraud
    sampled = pd.concat(
        [
            fraud.iloc[:n_fraud],
            legit.sample(n=min(len(legit), n_legit), random_state=42),
        ],
        axis=0,
    ).sort_index()
    return sampled.reset_index(drop=True)


def train_card() -> dict[str, Any]:
    plugin = CardFraudPlugin()
    train_raw = pd.read_csv(PROJECT_ROOT / "data" / "card" / "fraudTrain.csv")
    test_raw = pd.read_csv(PROJECT_ROOT / "data" / "card" / "fraudTest.csv")

    train_raw["_dt"] = pd.to_datetime(train_raw["trans_date_trans_time"], utc=True)
    train_raw = train_raw.sort_values("_dt", kind="mergesort").reset_index(drop=True)
    test_raw["_dt"] = pd.to_datetime(test_raw["trans_date_trans_time"], utc=True)
    test_raw = test_raw.sort_values("_dt", kind="mergesort").reset_index(drop=True)

    split_idx = int(len(train_raw) * 0.80)
    tr_df = train_raw.iloc[:split_idx]
    fallback_avg = float(tr_df["amt"].median())

    full_train_X, tracker = plugin.extract_batch_features(
        train_raw, fallback_avg_amount=fallback_avg
    )
    X_train = full_train_X.iloc[:split_idx]
    y_train = train_raw["is_fraud"].iloc[:split_idx].to_numpy(dtype=int)
    X_val = full_train_X.iloc[split_idx:]
    y_val = train_raw["is_fraud"].iloc[split_idx:].to_numpy(dtype=int)
    val_times = train_raw["_dt"].iloc[split_idx:].reset_index(drop=True)

    X_test, _ = plugin.extract_batch_features(
        test_raw, fallback_avg_amount=fallback_avg, tracker=tracker
    )
    y_test = test_raw["is_fraud"].to_numpy(dtype=int)
    test_times = test_raw["_dt"].reset_index(drop=True)

    replay_cols = [
        "trans_date_trans_time",
        "cc_num",
        "merchant",
        "category",
        "amt",
        "city",
        "state",
        "lat",
        "long",
        "dob",
        "trans_num",
        "merch_lat",
        "merch_long",
        "is_fraud",
    ]
    replay_df = _build_replay_sample(test_raw[replay_cols], "is_fraud", limit=2000)

    cat_cols = ["category", "channel"]
    num_cols = [c for c in CARD_FEATURE_COLUMNS if c not in cat_cols]
    return train_and_select_model(
        domain_id="card",
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        val_times=val_times,
        X_test=X_test,
        y_test=y_test,
        test_times=test_times,
        numeric_cols=num_cols,
        categorical_cols=cat_cols,
        fallback_avg_amount=fallback_avg,
        replay_df=replay_df,
        fixed_review_threshold=0.30,
        fixed_block_threshold=0.75,
        compute_error_summary=True,
    )


def _run_paysim_ablation_on_validation(
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    X_val: pd.DataFrame,
    y_val: np.ndarray,
) -> dict[str, Any]:
    """Evaluate PaySim on validation ONLY without full-balance-drain features."""
    val_split_idx = max(1, len(X_val) // 2)
    X_val_fit, y_val_fit = X_val.iloc[:val_split_idx], y_val[:val_split_idx]
    X_val_eval, y_val_eval = X_val.iloc[val_split_idx:], y_val[val_split_idx:]
    scale_pos = float((len(y_train) - int(y_train.sum())) / max(int(y_train.sum()), 1))

    scenarios = {
        "without_drain_flags": [
            c for c in BANK_TRANSFER_FEATURE_COLUMNS
            if c not in {"is_full_drain_attempt", "amt_to_oldbalance_ratio"}
        ],
        "without_any_origin_balance": [
            c for c in BANK_TRANSFER_FEATURE_COLUMNS
            if c not in {"is_full_drain_attempt", "amt_to_oldbalance_ratio", "oldbalance_org", "zero_balance_origin"}
        ],
    }

    ablation_results: dict[str, Any] = {}
    for name, cols in scenarios.items():
        cat_cols = ["transfer_type"]
        num_cols = [c for c in cols if c not in cat_cols]
        pipe = Pipeline(
            steps=[
                ("prep", build_preprocessor(num_cols, cat_cols)),
                (
                    "clf",
                    XGBClassifier(
                        n_estimators=180,
                        max_depth=6,
                        learning_rate=0.08,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        scale_pos_weight=scale_pos,
                        tree_method="hist",
                        eval_metric="aucpr",
                        random_state=42,
                        n_jobs=-1,
                    ),
                ),
            ]
        )
        pipe.fit(X_train[cols], y_train)
        raw_fit = pipe.predict_proba(X_val_fit[cols])[:, 1]
        raw_eval = pipe.predict_proba(X_val_eval[cols])[:, 1]
        cal, _ = fit_best_calibrator(y_val_fit, raw_fit, y_val_eval, raw_eval)
        cal_eval = cal.transform(raw_eval)
        t_tuned = tune_f1_threshold(y_val_eval, cal_eval)
        metrics = compute_classification_metrics(y_val_eval, cal_eval, threshold=t_tuned)
        ablation_results[name] = {
            "features_used": cols,
            "calibrator": cal.method,
            **metrics,
        }
        print(
            f"  [bank_transfer ablation: {name}] Val-Eval PR-AUC={metrics['pr_auc']:.4f}, "
            f"F1={metrics['f1']:.4f} (P={metrics['precision']:.4f}, R={metrics['recall']:.4f})",
            flush=True,
        )
    return ablation_results


def train_bank_transfer() -> dict[str, Any]:
    plugin = BankTransferFraudPlugin()
    df = pd.read_csv(
        PROJECT_ROOT / "data" / "bank_transfer" / "PS_20174392719_1491204439457_log.csv",
        usecols=["step", "type", "amount", "nameOrig", "oldbalanceOrg", "nameDest", "oldbalanceDest", "isFraud"],
    )
    df = df.sort_values("step", kind="mergesort").reset_index(drop=True)

    # Contiguous chronological tail of step<=400 (steps 307..400 = 1.5M rows out of 5,787,030)
    # preserves natural class prevalence without synthetic resampling while keeping RF/LR fit under RAM limits.
    train_mask = df["step"] <= 400
    val_mask = (df["step"] > 400) & (df["step"] <= 560)
    test_mask = df["step"] > 560

    tr_slice = df.loc[train_mask].iloc[-1_500_000:].copy()
    val_slice = df.loc[val_mask].copy()
    te_slice = df.loc[test_mask].copy()

    fallback_avg = float(tr_slice["amount"].median())
    X_train = plugin.extract_batch_features(tr_slice)
    y_train = tr_slice["isFraud"].to_numpy(dtype=int)

    X_val = plugin.extract_batch_features(val_slice)
    y_val = val_slice["isFraud"].to_numpy(dtype=int)
    val_times = pd.Series([PAYSIM_BASE_EPOCH + pd.Timedelta(hours=int(s)) for s in val_slice["step"]])

    X_test = plugin.extract_batch_features(te_slice)
    y_test = te_slice["isFraud"].to_numpy(dtype=int)
    test_times = pd.Series([PAYSIM_BASE_EPOCH + pd.Timedelta(hours=int(s)) for s in te_slice["step"]])

    ablation_report = _run_paysim_ablation_on_validation(X_train, y_train, X_val, y_val)

    replay_df = _build_replay_sample(te_slice, "isFraud", limit=2000)

    cat_cols = ["transfer_type"]
    num_cols = [c for c in BANK_TRANSFER_FEATURE_COLUMNS if c not in cat_cols]
    sampling_notes = {
        "total_paysim_rows": int(len(df)),
        "pre_val_rows_step_le_400": int(train_mask.sum()),
        "train_window": f"steps {int(tr_slice['step'].min())}..{int(tr_slice['step'].max())} (latest 1,500,000 contiguous rows of step<=400)",
        "val_window": "steps 401..560 (381,685 rows, 1,708 frauds)",
        "test_window": "steps 561..743 (193,905 rows, 2,028 frauds)",
        "removed_zero_history_features": [
            "tx_count_1h",
            "spend_1h",
            "tx_count_24h",
            "spend_24h",
            "amt_to_avg_ratio",
        ],
    }

    result = train_and_select_model(
        domain_id="bank_transfer",
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        val_times=val_times,
        X_test=X_test,
        y_test=y_test,
        test_times=test_times,
        numeric_cols=num_cols,
        categorical_cols=cat_cols,
        fallback_avg_amount=fallback_avg,
        replay_df=replay_df,
        target_block_precision=0.90,
        target_review_recall=0.95,
        extra_config={
            "maturity": "experimental",
            "sampling_methodology": sampling_notes,
            "ablation_without_drain": ablation_report,
        },
    )
    metrics_path = ARTIFACTS_DIR / "bank_transfer" / "metrics.json"
    metrics_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def prepare_account_takeover_rules_artifact() -> dict[str, Any]:
    """Export rules-only configuration and test replay sample for Account Takeover (no ML)."""
    ato_dir = ARTIFACTS_DIR / "account_takeover"
    ato_dir.mkdir(parents=True, exist_ok=True)
    stale_model = ato_dir / "model.joblib"
    stale_model.unlink(missing_ok=True)
    stale_metrics = ato_dir / "metrics.json"
    stale_metrics.unlink(missing_ok=True)

    df = pd.read_csv(PROJECT_ROOT / "data" / "account_takeover" / "login_anomaly_dataset.csv")
    df["_dt"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df.sort_values("_dt", kind="mergesort").reset_index(drop=True)
    test_slice = df.iloc[int(len(df) * 0.85):]
    replay_cols = [
        "user_id",
        "timestamp",
        "country",
        "device_type",
        "operating_system",
        "browser",
        "login_success",
        "failed_attempts",
        "vpn_used",
        "new_device",
        "anomaly",
    ]
    replay_df = _build_replay_sample(test_slice[replay_cols], "anomaly", limit=2000)
    replay_df.to_csv(ato_dir / "replay_sample.csv", index=False)

    rules_spec = {
        "fraud_domain": "account_takeover",
        "scoring_mode": "rules_only",
        "score_label": "rule score",
        "version": "rules-account_takeover-v1.0.0",
        "additive_formula": "rule score = min(1.0, sum(triggered rule risk_boost weights))",
        "rationale": (
            "Dataset audit showed login_anomaly_dataset.csv encodes anomaly==1 deterministically "
            "via (vpn_used | new_device | login_success==0 | failed_attempts>=3) with 0 mismatches; "
            "running transparently as explicit additive rules (labelled 'rule score') rather than ML. "
            "VPN use alone contributes 0.15 (< 0.25 Review threshold), so solo VPN logins do not trigger Review."
        ),
        "rule_weights": [
            {"rule_id": "vpn_login", "condition": "vpn_used == 1 (known device)", "weight": 0.15},
            {"rule_id": "new_device_login", "condition": "new_device == 1 (no VPN)", "weight": 0.25},
            {"rule_id": "vpn_new_device", "condition": "vpn_used == 1 AND new_device == 1", "weight": 0.40},
            {"rule_id": "credential_stuffing_attempts", "condition": "failed_attempts >= 4 / >= 6", "weight": "0.25 / 0.35"},
            {"rule_id": "failed_auth_lockout_risk", "condition": "login_success == 0 AND failed_attempts >= 3", "weight": 0.20},
            {"rule_id": "geo_country_shift", "condition": "country changed since last login", "weight": 0.25},
            {"rule_id": "velocity_burst_1h", "condition": ">= 4 login attempts in past 1h", "weight": 0.25},
        ],
        "review_threshold": 0.25,
        "block_threshold": 0.55,
    }
    (ato_dir / "rules_spec.json").write_text(json.dumps(rules_spec, indent=2), encoding="utf-8")
    return rules_spec


def hide_unused_domain_artifacts() -> None:
    """Remove unused ML artifacts for hidden domains (ecommerce, custom) until useful."""
    for hidden_dom in ("ecommerce", "custom"):
        target = ARTIFACTS_DIR / hidden_dom
        if target.exists():
            shutil.rmtree(target)


def train_custom_from_csv(
    csv_path: Path,
    column_mapping: dict[str, str],
    target_col: str,
    extra_columns: list[str] | None = None,
) -> dict[str, Any]:
    """Train the Generic/Custom domain model from any column-mapped labeled CSV."""
    plugin = CustomFraudPlugin()
    df = pd.read_csv(csv_path)
    if target_col not in df.columns:
        raise ValueError(f"Target column '{target_col}' not found in CSV.")

    time_col = column_mapping.get("event_time")
    if time_col and time_col in df.columns:
        df["_dt"] = pd.to_datetime(df[time_col], utc=True, errors="coerce")
        df = df.sort_values("_dt", kind="mergesort").reset_index(drop=True)
    else:
        df["_dt"] = pd.date_range("2026-01-01", periods=len(df), freq="15min", tz="UTC")

    n = len(df)
    tr_end = int(n * 0.70)
    val_end = int(n * 0.85)
    amt_col = column_mapping.get("amount")
    fallback_avg = (
        float(pd.to_numeric(df.iloc[:tr_end][amt_col], errors="coerce").median())
        if amt_col and amt_col in df.columns
        else 150.0
    )

    extras = extra_columns or []
    full_X, _ = plugin.extract_batch_features(
        df,
        column_mapping=column_mapping,
        fallback_avg_amount=fallback_avg,
        extra_columns=extras,
    )
    y_all = df[target_col].astype(int).to_numpy()
    X_train, y_train = full_X.iloc[:tr_end], y_all[:tr_end]
    X_val, y_val = full_X.iloc[tr_end:val_end], y_all[tr_end:val_end]
    X_test, y_test = full_X.iloc[val_end:], y_all[val_end:]
    val_times = df["_dt"].iloc[tr_end:val_end].reset_index(drop=True)
    test_times = df["_dt"].iloc[val_end:].reset_index(drop=True)

    cat_cols = ["channel", "location"]
    for col in extras:
        if not pd.api.types.is_numeric_dtype(full_X[col]):
            cat_cols.append(col)
    num_cols = [c for c in full_X.columns if c not in cat_cols]

    replay_source = pd.DataFrame(
        {
            "entity_id": df.iloc[val_end:][column_mapping["entity_id"]].astype(str),
            "event_time": df.iloc[val_end:][time_col].astype(str) if time_col and time_col in df else "",
            "amount": df.iloc[val_end:][amt_col] if amt_col and amt_col in df else 0.0,
            "channel": df.iloc[val_end:][column_mapping["channel"]].astype(str)
            if column_mapping.get("channel") in df
            else "unknown",
            "location": df.iloc[val_end:][column_mapping["location"]].astype(str)
            if column_mapping.get("location") in df
            else "unknown",
            "is_fraud": y_test,
        }
    )
    for col in extras:
        replay_source[col] = df.iloc[val_end:][col].values
    replay_df = _build_replay_sample(replay_source, "is_fraud", limit=2000)

    return train_and_select_model(
        domain_id="custom",
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        val_times=val_times,
        X_test=X_test,
        y_test=y_test,
        test_times=test_times,
        numeric_cols=num_cols,
        categorical_cols=cat_cols,
        fallback_avg_amount=fallback_avg,
        replay_df=replay_df,
        extra_config={
            "column_mapping": column_mapping,
            "target_col": target_col,
            "extra_columns": extras,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Train FraudShield ML models.")
    parser.add_argument(
        "--domains",
        nargs="+",
        default=["card", "bank_transfer", "account_takeover"],
        choices=["card", "bank_transfer", "account_takeover"],
        help="Active domains to train/prepare.",
    )
    args = parser.parse_args()

    hide_unused_domain_artifacts()
    results: dict[str, Any] = {}
    if "card" in args.domains:
        print("\n=== Training main product domain: card ===", flush=True)
        results["card"] = train_card()
    if "bank_transfer" in args.domains:
        print("\n=== Training experimental domain: bank_transfer ===", flush=True)
        results["bank_transfer"] = train_bank_transfer()
    if "account_takeover" in args.domains:
        print("\n=== Preparing rules-only domain: account_takeover ===", flush=True)
        results["account_takeover"] = prepare_account_takeover_rules_artifact()

    print("\n=== Phase 3 Revised Summary ===", flush=True)
    for dom, info in results.items():
        if dom == "account_takeover":
            print(f"  {dom:16s} | RULES-ONLY ({info['version']}) | review>={info['review_threshold']}, block>={info['block_threshold']}", flush=True)
        else:
            tm = info["test_metrics"]
            print(
                f"  {dom:16s} | {info['winner_label']:26s} | "
                f"PR-AUC={tm['pr_auc']:.4f} | Block(t={tm['block_threshold']}) P={tm['block_tier']['precision']:.4f}/R={tm['block_tier']['recall']:.4f} | "
                f"Flagged(t={tm['review_threshold']}) R={tm['flagged_tier']['recall']:.4f}",
                flush=True,
            )


if __name__ == "__main__":
    main()
