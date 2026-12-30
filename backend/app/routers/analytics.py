"""Live database analytics overview and calibrated model performance metadata endpoints."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.config import PROJECT_ROOT
from backend.app.database import get_db
from backend.app.models import FraudEvent, ModelRun, User
from backend.app.schemas import ModelRunOut
from backend.app.security import require_roles
from backend.app.services.audit import ensure_visible_domain
from ml.domains import domain_registry

router = APIRouter(prefix="/api/v1", tags=["analytics"])


@router.get("/analytics/overview")
def get_analytics_overview(
    fraud_domain: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> dict[str, Any]:
    """Compute live dashboard KPIs, trends, and category/location breakdowns from FraudEvent."""
    visible_domains = domain_registry.list_ids(include_hidden=False)
    query = db.query(
        FraudEvent.fraud_domain,
        FraudEvent.event_time,
        FraudEvent.amount,
        FraudEvent.risk_level,
        FraudEvent.analyst_status,
        FraudEvent.channel,
        FraudEvent.location,
        FraudEvent.raw_attributes_json,
    )
    if fraud_domain:
        ensure_visible_domain(fraud_domain)
        query = query.filter(FraudEvent.fraud_domain == fraud_domain)
    else:
        query = query.filter(FraudEvent.fraud_domain.in_(visible_domains))

    rows = query.all()

    total_events = len(rows)
    block_count = 0
    review_count = 0
    legitimate_count = 0
    pending_alerts = 0
    confirmed_fraud = 0
    marked_safe = 0

    total_amount = 0.0
    flagged_amount = 0.0
    blocked_amount = 0.0
    confirmed_fraud_amount = 0.0

    domain_stats: dict[str, dict[str, Any]] = {}
    trend_buckets: dict[str, dict[str, Any]] = {}
    channel_stats: dict[str, dict[str, Any]] = {}
    location_stats: dict[str, dict[str, Any]] = {}

    for dom, evt_time, amount, risk_level, analyst_status, channel, location, raw_attrs in rows:
        amt = float(amount or 0.0)
        is_flagged = risk_level in ("Review", "Block")
        total_amount += amt

        if risk_level == "Block":
            block_count += 1
            flagged_amount += amt
            blocked_amount += amt
        elif risk_level == "Review":
            review_count += 1
            flagged_amount += amt
        else:
            legitimate_count += 1

        if is_flagged and analyst_status == "unreviewed":
            pending_alerts += 1
        if analyst_status == "confirmed_fraud":
            confirmed_fraud += 1
            confirmed_fraud_amount += amt
        elif analyst_status == "marked_safe":
            marked_safe += 1

        dom_entry = domain_stats.setdefault(
            dom,
            {
                "fraud_domain": dom,
                "total": 0,
                "flagged": 0,
                "block": 0,
                "review": 0,
                "legitimate": 0,
                "total_amount": 0.0,
                "flagged_amount": 0.0,
            },
        )
        dom_entry["total"] += 1
        dom_entry["total_amount"] += amt
        if risk_level == "Block":
            dom_entry["block"] += 1
            dom_entry["flagged"] += 1
            dom_entry["flagged_amount"] += amt
        elif risk_level == "Review":
            dom_entry["review"] += 1
            dom_entry["flagged"] += 1
            dom_entry["flagged_amount"] += amt
        else:
            dom_entry["legitimate"] += 1

        day_key = evt_time.strftime("%Y-%m-%d") if evt_time else "unknown"
        t_entry = trend_buckets.setdefault(
            day_key,
            {
                "bucket": day_key,
                "total": 0,
                "flagged": 0,
                "block": 0,
                "review": 0,
                "legitimate": 0,
                "flagged_amount": 0.0,
            },
        )
        t_entry["total"] += 1
        if risk_level == "Block":
            t_entry["block"] += 1
            t_entry["flagged"] += 1
            t_entry["flagged_amount"] += amt
        elif risk_level == "Review":
            t_entry["review"] += 1
            t_entry["flagged"] += 1
            t_entry["flagged_amount"] += amt
        else:
            t_entry["legitimate"] += 1

        cat_label = None
        if dom == "card" and isinstance(raw_attrs, dict):
            cat_label = raw_attrs.get("category")
        group_name = str(cat_label or channel or "unknown")
        ch_entry = channel_stats.setdefault(group_name, {"name": group_name, "total": 0, "flagged": 0})
        ch_entry["total"] += 1
        if is_flagged:
            ch_entry["flagged"] += 1

        loc_name = str(location or "Unknown")
        loc_entry = location_stats.setdefault(loc_name, {"name": loc_name, "total": 0, "flagged": 0})
        loc_entry["total"] += 1
        if is_flagged:
            loc_entry["flagged"] += 1

    flagged_count = block_count + review_count

    domain_breakdown = []
    for item in domain_stats.values():
        item["total_amount"] = round(item["total_amount"], 2)
        item["flagged_amount"] = round(item["flagged_amount"], 2)
        item["flagged_rate"] = round(item["flagged"] / item["total"], 4) if item["total"] else 0.0
        domain_breakdown.append(item)

    risk_trends = sorted(trend_buckets.values(), key=lambda x: x["bucket"])[-60:]
    for entry in risk_trends:
        entry["flagged_amount"] = round(entry["flagged_amount"], 2)

    top_categories = sorted(
        (
            {
                **item,
                "flagged_rate": round(item["flagged"] / item["total"], 4) if item["total"] else 0.0,
            }
            for item in channel_stats.values()
        ),
        key=lambda x: (x["flagged"], x["total"]),
        reverse=True,
    )[:10]

    top_locations = sorted(
        (
            {
                **item,
                "flagged_rate": round(item["flagged"] / item["total"], 4) if item["total"] else 0.0,
            }
            for item in location_stats.values()
        ),
        key=lambda x: (x["flagged"], x["total"]),
        reverse=True,
    )[:10]

    return {
        "fraud_domain_filter": fraud_domain or "all",
        "kpis": {
            "total_events": total_events,
            "flagged_count": flagged_count,
            "block_count": block_count,
            "review_count": review_count,
            "legitimate_count": legitimate_count,
            "flagged_rate": round(flagged_count / total_events, 4) if total_events else 0.0,
            "pending_alerts_count": pending_alerts,
            "confirmed_fraud_count": confirmed_fraud,
            "marked_safe_count": marked_safe,
            "total_amount": round(total_amount, 2),
            "flagged_amount": round(flagged_amount, 2),
            "blocked_amount": round(blocked_amount, 2),
            "confirmed_fraud_amount": round(confirmed_fraud_amount, 2),
        },
        "domain_breakdown": domain_breakdown,
        "risk_trends": risk_trends,
        "top_categories_or_channels": top_categories,
        "top_locations": top_locations,
    }


def _load_metrics_artifact(fraud_domain: str) -> dict[str, Any]:
    path = PROJECT_ROOT / "ml" / "artifacts" / fraud_domain / "metrics.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/models")
def list_models_performance(
    fraud_domain: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> dict[str, Any]:
    """Return active ML model runs, validation calibration/thresholds, money impact, and rules-only domain spec."""
    visible_domains = domain_registry.list_ids(include_hidden=False)
    if fraud_domain:
        ensure_visible_domain(fraud_domain)
        target_domains = [fraud_domain]
    else:
        target_domains = visible_domains

    runs = (
        db.query(ModelRun)
        .filter(ModelRun.fraud_domain.in_(target_domains))
        .order_by(ModelRun.is_active.desc(), ModelRun.trained_at.desc())
        .all()
    )

    ml_models_payload: list[dict[str, Any]] = []
    for run in runs:
        out = ModelRunOut.model_validate(run).model_dump()
        meta = domain_registry.get(run.fraud_domain).metadata
        artifact_metrics = _load_metrics_artifact(run.fraud_domain)
        out["display_name"] = meta.display_name
        out["maturity"] = meta.maturity
        out["scoring_mode"] = meta.scoring_mode
        out["recommended_review_threshold"] = artifact_metrics.get("recommended_review_threshold")
        out["recommended_block_threshold"] = artifact_metrics.get("recommended_block_threshold")
        out["val_thresholds"] = artifact_metrics.get("val_thresholds", {})
        out["val_calibration"] = artifact_metrics.get("val_calibration", {})
        out["val_money_impact"] = artifact_metrics.get("val_money_impact", {})
        out["test_calibration"] = artifact_metrics.get("test_calibration", {})
        out["test_money_impact"] = artifact_metrics.get("test_money_impact", {})
        out["error_analysis"] = artifact_metrics.get("error_analysis", {})
        ml_models_payload.append(out)

    rules_domains_payload: list[dict[str, Any]] = []
    for dom in target_domains:
        meta = domain_registry.get(dom).metadata
        if meta.scoring_mode != "rules_only":
            continue
        spec_path = PROJECT_ROOT / "ml" / "artifacts" / dom / "rules_spec.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8")) if spec_path.exists() else {}
        scored_count = int(db.query(FraudEvent).filter(FraudEvent.fraud_domain == dom).count())
        flagged_count = int(
            db.query(FraudEvent)
            .filter(FraudEvent.fraud_domain == dom, FraudEvent.risk_level.in_(["Review", "Block"]))
            .count()
        )
        rules_domains_payload.append(
            {
                "fraud_domain": dom,
                "display_name": meta.display_name,
                "maturity": meta.maturity,
                "scoring_mode": meta.scoring_mode,
                "scored_events": scored_count,
                "flagged_events": flagged_count,
                **spec,
            }
        )

    return {
        "ml_models": ml_models_payload,
        "rules_domains": rules_domains_payload,
    }
