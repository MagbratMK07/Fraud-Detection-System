"""Probability calibration, two-threshold validation tuning, money impact, and error analysis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)


def _logit(probs: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    p = np.clip(probs, eps, 1.0 - eps)
    return np.log(p / (1.0 - p))


@dataclass
class ProbabilityCalibrator:
    """Validation-fitted probability calibrator (isotonic or Platt sigmoid)."""

    method: str
    model: Any

    def transform(self, raw_probs: np.ndarray) -> np.ndarray:
        raw = np.asarray(raw_probs, dtype=float)
        if self.method == "isotonic":
            return np.clip(self.model.predict(raw), 0.0, 1.0)
        if self.method == "sigmoid":
            return np.clip(self.model.predict_proba(_logit(raw).reshape(-1, 1))[:, 1], 0.0, 1.0)
        return np.clip(raw, 0.0, 1.0)


def fit_best_calibrator(
    y_cal_fit: np.ndarray,
    raw_prob_fit: np.ndarray,
    y_cal_eval: np.ndarray,
    raw_prob_eval: np.ndarray,
) -> tuple[ProbabilityCalibrator, dict[str, Any]]:
    """Fit Isotonic & Platt scaling on val_fit and pick the lowest-Brier method on val_eval."""
    candidates: list[tuple[str, ProbabilityCalibrator]] = [
        ("uncalibrated", ProbabilityCalibrator("uncalibrated", None)),
    ]

    if len(np.unique(y_cal_fit)) > 1:
        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        iso.fit(raw_prob_fit, y_cal_fit)
        candidates.append(("isotonic", ProbabilityCalibrator("isotonic", iso)))

        platt = LogisticRegression(C=1e6, solver="lbfgs")
        platt.fit(_logit(raw_prob_fit).reshape(-1, 1), y_cal_fit)
        candidates.append(("sigmoid", ProbabilityCalibrator("sigmoid", platt)))

    results: dict[str, Any] = {}
    best_cal = candidates[0][1]
    best_brier = float("inf")

    for name, cal in candidates:
        probs = cal.transform(raw_prob_eval)
        report = compute_calibration_report(y_cal_eval, probs, n_bins=10)
        results[name] = report
        if report["brier_score"] < best_brier:
            best_brier = report["brier_score"]
            best_cal = cal

    return best_cal, {
        "selected_method": best_cal.method,
        "validation_eval_comparison": results,
    }


def compute_calibration_report(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    n_bins: int = 10,
) -> dict[str, Any]:
    """Compute Brier score, ECE, reliability bins, and ~80% confidence bucket empirical rate."""
    y_true_arr = np.asarray(y_true, dtype=int)
    y_prob_arr = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    brier = float(brier_score_loss(y_true_arr, y_prob_arr))

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins: list[dict[str, Any]] = []
    ece = 0.0
    n = len(y_true_arr) or 1

    for idx in range(n_bins):
        low = float(edges[idx])
        high = float(edges[idx + 1])
        if idx == n_bins - 1:
            mask = (y_prob_arr >= low) & (y_prob_arr <= high)
        else:
            mask = (y_prob_arr >= low) & (y_prob_arr < high)
        cnt = int(mask.sum())
        if cnt == 0:
            continue
        mean_pred = float(y_prob_arr[mask].mean())
        emp_rate = float(y_true_arr[mask].mean())
        gap = abs(emp_rate - mean_pred)
        ece += (cnt / n) * gap
        bins.append(
            {
                "bin_low": round(low, 2),
                "bin_high": round(high, 2),
                "count": cnt,
                "mean_pred": round(mean_pred, 4),
                "empirical_rate": round(emp_rate, 4),
                "abs_gap": round(gap, 4),
            }
        )

    near_80_mask = (y_prob_arr >= 0.70) & (y_prob_arr < 0.90)
    near_80_count = int(near_80_mask.sum())
    near_80_summary = {
        "range": [0.70, 0.90],
        "count": near_80_count,
        "mean_pred": round(float(y_prob_arr[near_80_mask].mean()), 4) if near_80_count else None,
        "empirical_rate": round(float(y_true_arr[near_80_mask].mean()), 4) if near_80_count else None,
    }

    return {
        "brier_score": round(brier, 6),
        "ece": round(float(ece), 6),
        "bins": bins,
        "near_80_bucket": near_80_summary,
    }


def evaluate_threshold_tier(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
    duration_days: float,
) -> dict[str, Any]:
    """Compute precision, recall, F1, confusion matrix, and daily alert volume at a threshold."""
    y_pred = (y_prob >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    alerts_total = int(tp + fp)
    days = max(duration_days, 1e-3)
    return {
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "alerts_total": alerts_total,
        "daily_alert_volume": round(alerts_total / days, 2),
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
    }


def evaluate_two_thresholds(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    t_review: float,
    t_block: float,
    duration_days: float,
) -> dict[str, Any]:
    """Evaluate Block tier (>= t_block), Flagged tier (>= t_review), and Review-only band."""
    days = max(duration_days, 1e-3)
    block_tier = evaluate_threshold_tier(y_true, y_prob, t_block, days)
    flagged_tier = evaluate_threshold_tier(y_true, y_prob, t_review, days)

    review_band_mask = (y_prob >= t_review) & (y_prob < t_block)
    band_count = int(review_band_mask.sum())
    band_fraud = int(y_true[review_band_mask].sum()) if band_count else 0

    pr_auc = float(average_precision_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0
    roc_auc = float(roc_auc_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0

    return {
        "duration_days": round(float(days), 2),
        "pr_auc": round(pr_auc, 4),
        "roc_auc": round(roc_auc, 4),
        "review_threshold": round(float(t_review), 4),
        "block_threshold": round(float(t_block), 4),
        "block_tier": block_tier,
        "flagged_tier": flagged_tier,
        "review_only_band": {
            "count": band_count,
            "fraud_caught": band_fraud,
            "precision_in_band": round(band_fraud / band_count, 4) if band_count else 0.0,
            "daily_alert_volume": round(band_count / days, 2),
        },
    }


def tune_two_thresholds_on_validation(
    y_val: np.ndarray,
    y_val_prob: np.ndarray,
    duration_days: float,
    target_block_precision: float = 0.85,
    target_review_recall: float = 0.90,
    min_block_threshold: float = 0.75,
) -> dict[str, Any]:
    """Select Review & Block thresholds strictly on validation calibrated probabilities.

    - Block threshold: >= min_block_threshold (calibrated high confidence so ambiguous
      cases route to Review instead of auto-blocking), maximizing recall (tie-broken by F1)
      subject to cumulative precision >= target_block_precision.
    - Review threshold: < Block threshold, maximizes precision (tie-broken by F1) subject to
      overall recall >= target_review_recall (falls back to max-F2 threshold < Block).
    """
    grid = [round(float(x), 2) for x in np.linspace(0.05, 0.95, 19)]

    # 1. Select Block threshold with calibrated minimum probability floor
    block_candidates: list[tuple[float, float, float, float]] = []
    fallback_block: list[tuple[float, float, float]] = []
    for t in grid:
        if t < min_block_threshold:
            continue
        preds = (y_val_prob >= t).astype(int)
        if preds.sum() == 0:
            continue
        p = float(precision_score(y_val, preds, zero_division=0))
        r = float(recall_score(y_val, preds, zero_division=0))
        f1 = float(f1_score(y_val, preds, zero_division=0))
        fallback_block.append((f1, p, t))
        if p >= target_block_precision:
            block_candidates.append((r, f1, p, t))

    if block_candidates:
        block_candidates.sort(reverse=True)
        t_block = block_candidates[0][3]
    elif fallback_block:
        fallback_block.sort(reverse=True)
        t_block = fallback_block[0][2]
    else:
        t_block = 0.80

    # 2. Select Review threshold strictly below t_block
    review_grid = [t for t in grid if t < t_block]
    review_candidates: list[tuple[float, float, float]] = []
    fallback_review: list[tuple[float, float, float]] = []
    for t in review_grid:
        preds = (y_val_prob >= t).astype(int)
        p = float(precision_score(y_val, preds, zero_division=0))
        r = float(recall_score(y_val, preds, zero_division=0))
        f2 = (5.0 * p * r / (4.0 * p + r)) if (4.0 * p + r) > 0 else 0.0
        fallback_review.append((f2, p, t))
        if r >= target_review_recall:
            review_candidates.append((p, r, t))

    if review_candidates:
        review_candidates.sort(reverse=True)
        t_review = review_candidates[0][2]
    elif fallback_review:
        fallback_review.sort(reverse=True)
        t_review = fallback_review[0][2]
    else:
        t_review = round(max(0.05, t_block * 0.4), 2)

    return evaluate_two_thresholds(y_val, y_val_prob, t_review, t_block, duration_days)


def compute_money_impact(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    amounts: np.ndarray,
    t_review: float,
    t_block: float,
) -> dict[str, Any]:
    """Compute dollar value of fraud caught/missed and genuine transactions wrongly flagged."""
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(y_prob, dtype=float)
    amt = np.asarray(amounts, dtype=float)

    fraud_mask = y == 1
    legit_mask = y == 0
    block_mask = p >= t_block
    flagged_mask = p >= t_review
    review_only_mask = (p >= t_review) & (p < t_block)

    total_fraud_val = float(amt[fraud_mask].sum())
    total_legit_val = float(amt[legit_mask].sum())

    caught_block_val = float(amt[fraud_mask & block_mask].sum())
    caught_flagged_val = float(amt[fraud_mask & flagged_mask].sum())
    missed_fraud_val = float(amt[fraud_mask & (~flagged_mask)].sum())

    fp_block_val = float(amt[legit_mask & block_mask].sum())
    fp_review_val = float(amt[legit_mask & review_only_mask].sum())
    fp_total_val = float(amt[legit_mask & flagged_mask].sum())

    return {
        "total_fraud_value": round(total_fraud_val, 2),
        "total_genuine_value": round(total_legit_val, 2),
        "fraud_value_caught_block": round(caught_block_val, 2),
        "fraud_value_caught_block_share": round(caught_block_val / total_fraud_val, 4) if total_fraud_val > 0 else 0.0,
        "fraud_value_caught_flagged": round(caught_flagged_val, 2),
        "fraud_value_caught_flagged_share": round(caught_flagged_val / total_fraud_val, 4) if total_fraud_val > 0 else 0.0,
        "fraud_value_missed": round(missed_fraud_val, 2),
        "fraud_value_missed_share": round(missed_fraud_val / total_fraud_val, 4) if total_fraud_val > 0 else 0.0,
        "genuine_value_wrongly_blocked": round(fp_block_val, 2),
        "genuine_value_wrongly_reviewed": round(fp_review_val, 2),
        "genuine_value_wrongly_flagged_total": round(fp_total_val, 2),
        "genuine_value_wrongly_flagged_share": round(fp_total_val / total_legit_val, 6) if total_legit_val > 0 else 0.0,
    }


def _bucket_amount(series: pd.Series) -> pd.Series:
    return pd.cut(
        series,
        bins=[-0.01, 50.0, 250.0, 1000.0, float("inf")],
        labels=["<$50", "$50-$250", "$250-$1000", ">=$1000"],
    ).astype(str)


def _bucket_distance(series: pd.Series) -> pd.Series:
    return pd.cut(
        series,
        bins=[-0.01, 25.0, 100.0, float("inf")],
        labels=["<25km", "25-100km", ">=100km"],
    ).astype(str)


def _summarize_error_slice(sub: pd.DataFrame) -> dict[str, Any]:
    if sub.empty:
        return {"count": 0}
    return {
        "count": int(len(sub)),
        "total_amount": round(float(sub["amount"].sum()), 2),
        "median_amount": round(float(sub["amount"].median()), 2),
        "mean_amount": round(float(sub["amount"].mean()), 2),
        "night_share": round(float(sub["is_night"].mean()), 4),
        "zero_1h_velocity_share": round(float((sub["tx_count_1h"] == 0).mean()), 4),
        "top_categories": {str(k): int(v) for k, v in sub["category"].value_counts().head(5).items()},
        "amount_buckets": {str(k): int(v) for k, v in _bucket_amount(sub["amount"]).value_counts().items()},
        "distance_buckets": {str(k): int(v) for k, v in _bucket_distance(sub["distance_km"]).value_counts().items()},
        "channels": {str(k): int(v) for k, v in sub["channel"].value_counts().items()},
    }


def summarize_card_errors(
    X_features: pd.DataFrame,
    y_true: np.ndarray,
    y_prob: np.ndarray,
    t_review: float,
    t_block: float,
) -> dict[str, Any]:
    """Summarize missed card frauds (FN) and false alarms (FP) by category, amount, night, velocity, distance."""
    df = X_features.reset_index(drop=True).copy()
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(y_prob, dtype=float)

    fn_mask = (y == 1) & (p < t_review)
    fp_flagged_mask = (y == 0) & (p >= t_review)
    fp_block_mask = (y == 0) & (p >= t_block)

    return {
        "missed_fraud_fn": _summarize_error_slice(df.loc[fn_mask]),
        "false_alarm_flagged_fp": _summarize_error_slice(df.loc[fp_flagged_mask]),
        "false_alarm_block_fp": _summarize_error_slice(df.loc[fp_block_mask]),
    }
