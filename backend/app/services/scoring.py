"""Unified domain-agnostic scoring service with calibration, SHAP top-3 reasons, and rules-only mode."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Protocol

import joblib
import numpy as np
import pandas as pd
import shap
import xgboost as xgb
from sqlalchemy.orm import Session

from backend.app.models import FraudEvent, ModelRun, SystemSetting
from backend.app.security import hash_entity, mask_entity
from ml.domains import (
    FraudDomainPlugin,
    NormalizedEvent,
    PriorEventRecord,
    ReasonItem,
    RuleCheckResult,
    domain_registry,
)
from ml.features_common import ensure_utc


class ModelNotTrainedError(RuntimeError):
    """Raised when scoring is requested for a domain with no active trained model."""


class PredictorProtocol(Protocol):
    """Protocol for an injectable or joblib-loaded domain model predictor."""

    version: str
    fallback_avg_amount: float | None

    def predict_proba_and_reasons(
        self,
        features: dict[str, float | int | str],
    ) -> tuple[float, list[ReasonItem]]:
        ...


def _format_feature_value(feature: str, value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        if "ratio" in feature:
            return f"{float(value):.2f}x"
        if "distance" in feature:
            return f"{float(value):.1f} km"
        if "amt" in feature or "amount" in feature or "spend" in feature or "balance" in feature:
            return f"${float(value):,.2f}"
        if float(value).is_integer():
            return str(int(value))
        return f"{float(value):.2f}"
    return str(value)


class JoblibDomainPredictor:
    """Loads a saved scikit-learn/XGBoost artifact bundle with calibrator and SHAP explainer."""

    def __init__(self, artifact_path: Path, version: str) -> None:
        bundle = joblib.load(artifact_path)
        self.pipeline = bundle["pipeline"]
        self.calibrator = bundle.get("calibrator")
        self.feature_columns: list[str] = list(bundle["feature_columns"])
        self.feature_importances: dict[str, float] = dict(
            bundle.get("feature_importances", {})
        )
        self.baseline_means: dict[str, float] = dict(bundle.get("baseline_means", {}))
        self.fallback_avg_amount: float | None = bundle.get("fallback_avg_amount")
        self.version = version

        prep = self.pipeline.named_steps["prep"]
        self._transformed_names: list[str] = list(prep.get_feature_names_out())
        self._categorical_cols: list[str] = [
            col for name, _trans, cols in prep.transformers_ if name == "cat" for col in cols
        ]
        self._clf = self.pipeline.named_steps["clf"]
        self._rf_explainer = (
            shap.TreeExplainer(self._clf)
            if self._clf.__class__.__name__ == "RandomForestClassifier"
            else None
        )

    def _compute_transformed_shap(self, frame: pd.DataFrame) -> np.ndarray | None:
        prep = self.pipeline.named_steps["prep"]
        x_trans = prep.transform(frame)
        x_dense = x_trans.toarray() if hasattr(x_trans, "toarray") else np.asarray(x_trans, dtype=float)

        if isinstance(self._clf, xgb.XGBClassifier):
            dmat = xgb.DMatrix(x_dense)
            contribs = self._clf.get_booster().predict(dmat, pred_contribs=True)
            return np.asarray(contribs[0, :-1], dtype=float)

        if self._rf_explainer is not None:
            sv = self._rf_explainer.shap_values(x_dense)
            if isinstance(sv, list):
                return np.asarray(sv[1][0], dtype=float)
            arr = np.asarray(sv, dtype=float)
            if arr.ndim == 3:
                return arr[0, :, 1]
            return arr[0]

        if hasattr(self._clf, "coef_"):
            return np.asarray(x_dense[0] * self._clf.coef_[0], dtype=float)

        return None

    def _aggregate_shap_to_features(self, transformed_shap: np.ndarray) -> dict[str, float]:
        grouped: dict[str, float] = {col: 0.0 for col in self.feature_columns}
        cat_sorted = sorted(self._categorical_cols, key=len, reverse=True)
        for feat_name, shap_val in zip(self._transformed_names, transformed_shap):
            if feat_name.startswith("num__"):
                orig = feat_name[5:]
                grouped[orig] = grouped.get(orig, 0.0) + float(shap_val)
            elif feat_name.startswith("cat__"):
                rem = feat_name[5:]
                matched = next((col for col in cat_sorted if rem.startswith(f"{col}_")), rem)
                grouped[matched] = grouped.get(matched, 0.0) + float(shap_val)
        return grouped

    def predict_proba_with_all_reasons(
        self,
        features: dict[str, float | int | str],
    ) -> tuple[float, list[ReasonItem]]:
        """Predict calibrated probability and return all feature attributions sorted by magnitude."""
        row = {col: features.get(col) for col in self.feature_columns}
        frame = pd.DataFrame([row])
        raw_proba = float(self.pipeline.predict_proba(frame)[0, 1])
        proba = (
            float(self.calibrator.transform([raw_proba])[0])
            if self.calibrator is not None
            else raw_proba
        )
        proba = max(0.0, min(1.0, proba))

        shap_by_feature: dict[str, float] | None = None
        transformed_shap = self._compute_transformed_shap(frame)
        if transformed_shap is not None:
            shap_by_feature = self._aggregate_shap_to_features(transformed_shap)

        reasons: list[ReasonItem] = []
        if shap_by_feature is not None:
            for col, shap_val in shap_by_feature.items():
                val_str = _format_feature_value(col, features.get(col))
                direction = "increases_risk" if shap_val >= 0.0 else "decreases_risk"
                sign = "+" if shap_val >= 0.0 else ""
                reasons.append(
                    ReasonItem(
                        source="model",
                        feature=col,
                        label=col.replace("_", " ").title(),
                        impact=round(abs(float(shap_val)), 4),
                        direction=direction,
                        detail=f"{col}={val_str} (SHAP {sign}{shap_val:.3f})",
                    )
                )
        else:
            for col in self.feature_columns:
                importance = float(self.feature_importances.get(col, 0.0))
                if importance <= 0.0:
                    continue
                val_str = _format_feature_value(col, features.get(col))
                reasons.append(
                    ReasonItem(
                        source="model",
                        feature=col,
                        label=col.replace("_", " ").title(),
                        impact=round(importance, 4),
                        direction="increases_risk" if proba >= 0.5 else "decreases_risk",
                        detail=f"{col}={val_str} (weight {importance:.3f})",
                    )
                )

        reasons.sort(key=lambda item: item.impact, reverse=True)
        return proba, reasons

    def predict_proba_and_reasons(
        self,
        features: dict[str, float | int | str],
    ) -> tuple[float, list[ReasonItem]]:
        proba, reasons = self.predict_proba_with_all_reasons(features)
        return proba, reasons[:3]


def classify_risk_level(
    probability: float,
    review_threshold: float,
    block_threshold: float,
) -> str:
    """Map combined fraud probability to Legitimate, Review, or Block."""
    if probability >= block_threshold:
        return "Block"
    if probability >= review_threshold:
        return "Review"
    return "Legitimate"


def combine_ml_and_rules(
    ml_probability: float,
    rule_score: float,
    rule_weight: float,
) -> float:
    """Combine ML probability with deterministic rule risk adjustment in [0, 1]."""
    clamped_ml = max(0.0, min(1.0, float(ml_probability)))
    clamped_rule = max(0.0, min(1.0, float(rule_score)))
    weight = max(0.0, min(1.0, float(rule_weight)))
    combined = (1.0 - weight) * clamped_ml + weight * max(clamped_ml, clamped_rule)
    return round(max(0.0, min(1.0, combined)), 6)


class ScoringService:
    """Single scoring orchestrator shared across Manual, CSV Upload, and Live Feed."""

    def __init__(
        self,
        predictor_resolver: Callable[[Session, str], PredictorProtocol] | None = None,
    ) -> None:
        self._predictor_resolver = predictor_resolver or self._load_active_predictor
        self._cache: dict[tuple[str, str], PredictorProtocol] = {}

    def _load_active_predictor(self, db: Session, fraud_domain: str) -> PredictorProtocol:
        active_run = (
            db.query(ModelRun)
            .filter(ModelRun.fraud_domain == fraud_domain, ModelRun.is_active.is_(True))
            .order_by(ModelRun.trained_at.desc())
            .first()
        )
        if active_run is None:
            raise ModelNotTrainedError(
                f"No active trained model found for fraud domain '{fraud_domain}'."
            )

        cache_key = (fraud_domain, active_run.version)
        if cache_key not in self._cache:
            artifact_path = Path(active_run.artifact_path)
            if not artifact_path.exists():
                raise ModelNotTrainedError(
                    f"Model artifact missing at '{artifact_path}' for version '{active_run.version}'."
                )
            self._cache[cache_key] = JoblibDomainPredictor(artifact_path, active_run.version)
        return self._cache[cache_key]

    def clear_cache(self) -> None:
        """Clear cached model bundles after retraining or model activation."""
        self._cache.clear()

    def _get_domain_thresholds(
        self,
        db: Session,
        plugin: FraudDomainPlugin,
    ) -> tuple[float, float, float]:
        setting = (
            db.query(SystemSetting)
            .filter(SystemSetting.fraud_domain == plugin.metadata.domain_id)
            .first()
        )
        if setting is not None:
            return (
                setting.review_threshold,
                setting.block_threshold,
                setting.rule_weight,
            )
        default_rule_weight = 1.0 if plugin.metadata.scoring_mode == "rules_only" else 0.0
        return (
            plugin.metadata.default_review_threshold,
            plugin.metadata.default_block_threshold,
            default_rule_weight,
        )

    def _fetch_prior_events(
        self,
        db: Session,
        fraud_domain: str,
        entity_hash: str,
        event_time: Any,
        limit: int = 500,
    ) -> list[PriorEventRecord]:
        cutoff = ensure_utc(event_time)
        rows = (
            db.query(FraudEvent)
            .filter(
                FraudEvent.fraud_domain == fraud_domain,
                FraudEvent.entity_hash == entity_hash,
                FraudEvent.event_time < cutoff,
            )
            .order_by(FraudEvent.event_time.desc())
            .limit(limit)
            .all()
        )
        rows.reverse()
        return [
            PriorEventRecord(
                event_time=ensure_utc(row.event_time),
                amount=row.amount,
                channel=row.channel,
                location=row.location,
                raw_attributes=row.raw_attributes_json or {},
            )
            for row in rows
        ]

    def score_event(
        self,
        db: Session,
        fraud_domain: str,
        raw_payload: dict[str, Any],
        source: str,
        batch_id: int | None = None,
        commit: bool = True,
    ) -> FraudEvent:
        """Validate, mask/hash entity, engineer prior-only features, score, and persist."""
        plugin = domain_registry.get(fraud_domain)
        normalized: NormalizedEvent = plugin.validate_and_normalize(raw_payload)
        event_time_utc = ensure_utc(normalized.event_time)

        entity_hash = hash_entity(normalized.raw_entity_id, fraud_domain)
        entity_masked = mask_entity(normalized.raw_entity_id, fraud_domain)
        prior_events = self._fetch_prior_events(
            db, fraud_domain, entity_hash, event_time_utc
        )

        review_t, block_t, rule_weight = self._get_domain_thresholds(db, plugin)

        if plugin.metadata.scoring_mode == "rules_only":
            features = plugin.extract_features(normalized, prior_events)
            triggered_rules: list[RuleCheckResult] = plugin.evaluate_rules(normalized, features)
            rule_score = round(min(1.0, sum(r.risk_boost for r in triggered_rules)), 6)
            ml_prob = 0.0
            final_prob = rule_score
            model_version = f"rules-{fraud_domain}-v1.0.0"

            rule_reasons = [
                ReasonItem(
                    source="rule",
                    feature=r.rule_id,
                    label=r.label,
                    impact=round(r.risk_boost, 4),
                    direction="increases_risk",
                    detail=r.detail,
                )
                for r in sorted(triggered_rules, key=lambda x: x.risk_boost, reverse=True)
            ]
            if not rule_reasons:
                rule_reasons = [
                    ReasonItem(
                        source="rule",
                        feature="rules_baseline_pass",
                        label="No anomalous login rules triggered",
                        impact=0.0,
                        direction="decreases_risk",
                        detail="No VPN/proxy, new-device, failed-burst, or geo-shift rule fired.",
                    )
                ]
            top_reasons = rule_reasons[:3]
        else:
            predictor = self._predictor_resolver(db, fraud_domain)
            fallback_avg = getattr(predictor, "fallback_avg_amount", None)
            features = (
                plugin.extract_features(normalized, prior_events, fallback_avg_amount=fallback_avg)
                if fallback_avg is not None
                else plugin.extract_features(normalized, prior_events)
            )
            triggered_rules = plugin.evaluate_rules(normalized, features)
            rule_score = round(min(1.0, sum(r.risk_boost for r in triggered_rules)), 6)

            if hasattr(predictor, "predict_proba_with_all_reasons"):
                ml_prob, model_reasons = predictor.predict_proba_with_all_reasons(features)
            else:
                ml_prob, model_reasons = predictor.predict_proba_and_reasons(features)
            ml_prob = round(max(0.0, min(1.0, ml_prob)), 6)
            final_prob = combine_ml_and_rules(ml_prob, rule_score, rule_weight)
            model_version = predictor.version
            risk_level = classify_risk_level(final_prob, review_t, block_t)

            # On flagged transactions, rank risk-raising factors first before risk-lowering ones
            if risk_level in ("Review", "Block"):
                ordered_reasons = sorted(
                    model_reasons,
                    key=lambda item: (0 if item.direction == "increases_risk" else 1, -item.impact),
                )
            else:
                ordered_reasons = sorted(
                    model_reasons,
                    key=lambda item: (0 if item.direction == "decreases_risk" else 1, -item.impact),
                )
            top_reasons = ordered_reasons[:3]

        risk_level = classify_risk_level(final_prob, review_t, block_t)

        event_row = FraudEvent(
            external_event_id=normalized.external_event_id,
            fraud_domain=fraud_domain,
            source=source,
            batch_id=batch_id,
            event_time=event_time_utc,
            entity_hash=entity_hash,
            entity_masked=entity_masked,
            amount=normalized.amount,
            currency=normalized.currency,
            channel=normalized.channel,
            location=normalized.location,
            raw_attributes_json=plugin.sanitize_raw_attributes(normalized),
            engineered_features_json=features,
            ml_probability=ml_prob,
            rule_score=rule_score,
            fraud_probability=final_prob,
            risk_level=risk_level,
            top_reasons_json=[asdict(r) for r in top_reasons],
            triggered_rules_json=[asdict(r) for r in triggered_rules],
            model_version=model_version,
            review_threshold_used=review_t,
            block_threshold_used=block_t,
            ground_truth_is_fraud=normalized.ground_truth_is_fraud,
            analyst_status="unreviewed",
        )
        db.add(event_row)
        if commit:
            db.commit()
            db.refresh(event_row)
        else:
            db.flush()
        return event_row
