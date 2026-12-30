"""Generic / Custom CSV fraud domain plugin supporting arbitrary mapped schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd

from ml.domains.base import (
    DomainFieldSpec,
    DomainMetadata,
    FraudDomainPlugin,
    NormalizedEvent,
    PriorEventRecord,
    RuleCheckResult,
)
from ml.features_common import (
    ChronologicalHistoryTracker,
    compute_strict_prior_velocity,
    ensure_utc,
    optional_float,
    optional_str,
    parse_event_datetime,
    require_non_empty_str,
)
from ml.rules_common import check_amount_spike, check_velocity_burst

CUSTOM_BASE_FEATURE_COLUMNS = [
    "amount",
    "channel",
    "location",
    "hour",
    "day_of_week",
    "is_night",
    "tx_count_1h",
    "spend_1h",
    "tx_count_24h",
    "spend_24h",
    "amt_to_avg_ratio",
]


def build_custom_feature_row(
    event: NormalizedEvent,
    velocity: dict[str, float | str],
    extra_feature_names: list[str] | None = None,
) -> dict[str, float | int | str]:
    """Deterministic generic feature constructor shared by baseline & custom-trained CSVs."""
    evt_utc = ensure_utc(event.event_time)
    hour = evt_utc.hour
    row: dict[str, float | int | str] = {
        "amount": float(event.amount) if event.amount is not None else 0.0,
        "channel": str(event.channel or "unknown"),
        "location": str(event.location or "unknown"),
        "hour": int(hour),
        "day_of_week": int(evt_utc.weekday()),
        "is_night": 1 if (hour < 6 or hour >= 22) else 0,
        "tx_count_1h": float(velocity["tx_count_1h"]),
        "spend_1h": float(velocity["spend_1h"]),
        "tx_count_24h": float(velocity["tx_count_24h"]),
        "spend_24h": float(velocity["spend_24h"]),
        "amt_to_avg_ratio": float(velocity["amt_to_avg_ratio"]),
    }

    if extra_feature_names:
        for col in extra_feature_names:
            if col not in row:
                val = event.attributes.get(col)
                if isinstance(val, bool):
                    row[col] = int(val)
                elif isinstance(val, (int, float)):
                    row[col] = float(val)
                elif val is not None and str(val).strip() != "":
                    try:
                        row[col] = float(val)
                    except ValueError:
                        row[col] = str(val)
                else:
                    row[col] = 0.0

    return row


class CustomFraudPlugin(FraudDomainPlugin):
    """Generic tabular fraud domain for arbitrary column-mapped datasets."""

    default_fallback_avg: float = 150.0

    @property
    def metadata(self) -> DomainMetadata:
        return DomainMetadata(
            domain_id="custom",
            display_name="Generic / Custom CSV",
            description="Hidden until user supplies a labeled CSV with verified predictive signal.",
            entity_label="Entity Identifier",
            supports_amount=True,
            default_currency="USD",
            default_review_threshold=0.35,
            default_block_threshold=0.75,
            maturity="hidden",
            scoring_mode="ml_plus_rules",
            visible_in_ui=False,
            recommended_dataset="data/custom/ or dataset data/bank_fraud.csv",
            fields=(
                DomainFieldSpec(
                    name="entity_id",
                    label="Entity ID (Account / Customer / User)",
                    field_type="string",
                    required=True,
                    sensitive=True,
                    example="CUST00103695",
                ),
                DomainFieldSpec(
                    name="event_time",
                    label="Event Timestamp (UTC)",
                    field_type="datetime",
                    required=False,
                    example="2026-12-30T11:30:00Z",
                ),
                DomainFieldSpec(
                    name="amount",
                    label="Amount (Optional)",
                    field_type="number",
                    required=False,
                    default=0.0,
                    example=495.00,
                ),
                DomainFieldSpec(
                    name="channel",
                    label="Channel / Payment Method",
                    field_type="string",
                    required=False,
                    default="unknown",
                    example="Mobile",
                ),
                DomainFieldSpec(
                    name="location",
                    label="Location / Country",
                    field_type="string",
                    required=False,
                    default="unknown",
                    example="London, UK",
                ),
            ),
        )

    def validate_and_normalize(self, payload: dict[str, Any]) -> NormalizedEvent:
        entity = require_non_empty_str(
            payload, "entity_id", "customer_id", "user_id", "account_id"
        )
        raw_time = payload.get("event_time") or payload.get("timestamp")
        event_time = (
            parse_event_datetime(raw_time)
            if raw_time is not None and str(raw_time).strip() != ""
            else datetime.now(timezone.utc)
        )
        amt_raw = payload.get("amount", payload.get("transaction_amount"))
        amt = (
            optional_float({"amount": amt_raw}, "amount", default=0.0)
            if amt_raw is not None and str(amt_raw).strip() != ""
            else None
        )
        channel = optional_str(payload, "channel", "payment_method", "device_type", default="unknown")
        location = optional_str(payload, "location", "country", "city", default="unknown")

        raw_gt = payload.get("is_fraud", payload.get("target"))
        gt = int(raw_gt) if raw_gt is not None and str(raw_gt).strip() != "" else None

        attrs = {
            k: v
            for k, v in payload.items()
            if k not in {"is_fraud", "target"}
        }
        attrs["entity_id"] = entity

        return NormalizedEvent(
            fraud_domain="custom",
            raw_entity_id=entity,
            event_time=event_time,
            amount=round(amt, 4) if amt is not None else None,
            currency="USD" if amt is not None else None,
            channel=channel,
            location=location,
            external_event_id=optional_str(payload, "external_event_id", "transaction_id"),
            ground_truth_is_fraud=gt,
            attributes=attrs,
        )

    def extract_features(
        self,
        event: NormalizedEvent,
        prior_events: list[PriorEventRecord],
        fallback_avg_amount: float | None = None,
    ) -> dict[str, float | int | str]:
        fallback = (
            self.default_fallback_avg
            if fallback_avg_amount is None
            else float(fallback_avg_amount)
        )
        velocity = compute_strict_prior_velocity(
            event.event_time,
            event.amount,
            prior_events,
            fallback_avg_amount=fallback,
        )
        extra_cols = [
            k
            for k in event.attributes
            if k not in {"entity_id", "event_time", "amount", "channel", "location"}
        ]
        return build_custom_feature_row(event, velocity, extra_feature_names=extra_cols)

    def extract_batch_features(
        self,
        df: pd.DataFrame,
        column_mapping: dict[str, str],
        fallback_avg_amount: float | None = None,
        extra_columns: list[str] | None = None,
    ) -> tuple[pd.DataFrame, ChronologicalHistoryTracker]:
        """Extract chronological features from an arbitrary CSV using column_mapping."""
        hist = ChronologicalHistoryTracker()
        fallback = (
            self.default_fallback_avg
            if fallback_avg_amount is None
            else float(fallback_avg_amount)
        )
        work = df.copy()
        entity_col = column_mapping["entity_id"]
        time_col = column_mapping.get("event_time")
        amt_col = column_mapping.get("amount")
        chan_col = column_mapping.get("channel")
        loc_col = column_mapping.get("location")

        if time_col and time_col in work.columns:
            work["_dt"] = pd.to_datetime(work[time_col], utc=True, errors="coerce").fillna(
                pd.Timestamp("2026-01-01T00:00:00Z")
            )
            work = work.sort_values("_dt", kind="mergesort")
        else:
            work["_dt"] = [
                pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(seconds=i)
                for i in range(len(work))
            ]

        entities = work[entity_col].astype(str).tolist()
        dts = work["_dt"].tolist()
        amts = work[amt_col].astype(float).tolist() if amt_col and amt_col in work else [None] * len(work)
        chans = work[chan_col].astype(str).tolist() if chan_col and chan_col in work else ["unknown"] * len(work)
        locs = work[loc_col].astype(str).tolist() if loc_col and loc_col in work else ["unknown"] * len(work)
        extras = extra_columns or []
        extra_records = work[extras].to_dict(orient="records") if extras else [{}] * len(work)

        rows: list[dict[str, float | int | str]] = []
        for idx in range(len(work)):
            ent = entities[idx]
            dt = dts[idx]
            amt = amts[idx]
            vel = hist.query_and_stage(ent, dt, amt, location=locs[idx], fallback_avg_amount=fallback)
            evt = NormalizedEvent(
                fraud_domain="custom",
                raw_entity_id=ent,
                event_time=dt,
                amount=amt,
                currency="USD" if amt is not None else None,
                channel=chans[idx],
                location=locs[idx],
                attributes=extra_records[idx],
            )
            rows.append(build_custom_feature_row(evt, vel, extra_feature_names=extras))

        cols = CUSTOM_BASE_FEATURE_COLUMNS + [c for c in extras if c not in CUSTOM_BASE_FEATURE_COLUMNS]
        return pd.DataFrame(rows, index=work.index)[cols], hist

    def evaluate_rules(
        self,
        event: NormalizedEvent,
        features: dict[str, float | int | str],
    ) -> list[RuleCheckResult]:
        rules: list[RuleCheckResult] = []
        burst = check_velocity_burst(
            float(features.get("tx_count_1h", 0.0)),
            threshold_count=4,
            entity_noun="events",
        )
        if burst:
            rules.append(burst)

        amt = float(features.get("amount", 0.0))
        ratio = float(features.get("amt_to_avg_ratio", 1.0))
        spike = check_amount_spike(
            event.amount,
            past_avg=amt / max(ratio, 1e-6),
            amt_to_avg_ratio=ratio,
            prior_count_total=1.0 if float(features.get("tx_count_24h", 0.0)) > 0 else 0.0,
            ratio_threshold=4.0,
            min_amount=100.0,
        )
        if spike:
            rules.append(spike)
        return rules
