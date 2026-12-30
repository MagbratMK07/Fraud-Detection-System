"""Payment & Card fraud domain plugin (Sparkov-compatible schema)."""

from __future__ import annotations

from datetime import datetime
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
    haversine_km,
    optional_float,
    optional_str,
    parse_event_datetime,
    require_float,
    require_non_empty_str,
)
from ml.rules_common import check_amount_spike, check_velocity_burst

CARD_CATEGORIES = (
    "entertainment",
    "food_dining",
    "gas_transport",
    "grocery_net",
    "grocery_pos",
    "health_fitness",
    "home",
    "kids_pets",
    "misc_net",
    "misc_pos",
    "personal_care",
    "shopping_net",
    "shopping_pos",
    "travel",
)

CARD_FEATURE_COLUMNS = [
    "amount",
    "category",
    "channel",
    "hour",
    "day_of_week",
    "is_night",
    "customer_age",
    "distance_km",
    "tx_count_1h",
    "spend_1h",
    "tx_count_24h",
    "spend_24h",
    "card_past_avg_amt",
    "amt_to_avg_ratio",
]


def _compute_age_years(dob_value: Any, event_time: datetime, explicit_age: Any) -> float:
    if explicit_age is not None and str(explicit_age).strip() != "":
        return max(18.0, min(110.0, float(explicit_age)))
    if dob_value is not None and str(dob_value).strip() != "":
        dob_dt = parse_event_datetime(str(dob_value).strip())
        days = (ensure_utc(event_time) - dob_dt).days
        return round(max(18.0, min(110.0, days / 365.25)), 2)
    return 35.0


def build_card_feature_row(
    event: NormalizedEvent,
    velocity: dict[str, float | str],
) -> dict[str, float | int | str]:
    """Single deterministic feature constructor shared by training and live scoring."""
    attrs = event.attributes
    evt_utc = ensure_utc(event.event_time)
    hour = evt_utc.hour
    day_of_week = evt_utc.weekday()
    is_night = 1 if (hour < 6 or hour >= 22) else 0
    dist_km = haversine_km(
        attrs.get("lat"),
        attrs.get("long"),
        attrs.get("merch_lat"),
        attrs.get("merch_long"),
    )
    return {
        "amount": float(event.amount or 0.0),
        "category": str(attrs.get("category", "misc_pos")),
        "channel": str(event.channel or "pos"),
        "hour": int(hour),
        "day_of_week": int(day_of_week),
        "is_night": int(is_night),
        "customer_age": float(attrs.get("customer_age", 35.0)),
        "distance_km": round(dist_km, 4),
        "tx_count_1h": float(velocity["tx_count_1h"]),
        "spend_1h": float(velocity["spend_1h"]),
        "tx_count_24h": float(velocity["tx_count_24h"]),
        "spend_24h": float(velocity["spend_24h"]),
        "card_past_avg_amt": float(velocity["entity_past_avg_amt"]),
        "amt_to_avg_ratio": float(velocity["amt_to_avg_ratio"]),
    }


class CardFraudPlugin(FraudDomainPlugin):
    """Fraud detection plugin for credit/debit card transactions."""

    default_fallback_avg: float = 50.0

    @property
    def metadata(self) -> DomainMetadata:
        return DomainMetadata(
            domain_id="card",
            display_name="Payment & Card",
            description="Primary production fraud scoring over card velocity, geo-distance, spend ratio, and MCC signals.",
            entity_label="Card Number (PAN)",
            supports_amount=True,
            default_currency="USD",
            default_review_threshold=0.30,
            default_block_threshold=0.75,
            maturity="production",
            scoring_mode="ml_plus_rules",
            visible_in_ui=True,
            recommended_dataset="data/card/fraudTrain.csv & fraudTest.csv (Sparkov)",
            fields=(
                DomainFieldSpec(
                    name="cc_num",
                    label="Card Number",
                    field_type="string",
                    required=True,
                    sensitive=True,
                    description="Card number (immediately masked and HMAC-hashed; never persisted raw).",
                    example="4532015112830366",
                ),
                DomainFieldSpec(
                    name="trans_date_trans_time",
                    label="Transaction Timestamp (UTC)",
                    field_type="datetime",
                    required=True,
                    example="2026-12-30T02:14:00Z",
                ),
                DomainFieldSpec(
                    name="amt",
                    label="Amount (USD)",
                    field_type="number",
                    required=True,
                    example=1240.50,
                ),
                DomainFieldSpec(
                    name="category",
                    label="Merchant Category",
                    field_type="select",
                    required=True,
                    options=CARD_CATEGORIES,
                    default="shopping_net",
                    example="shopping_net",
                ),
                DomainFieldSpec(
                    name="channel",
                    label="Channel",
                    field_type="select",
                    required=False,
                    options=("pos", "online", "mobile"),
                    default="online",
                    example="online",
                ),
                DomainFieldSpec(
                    name="merchant",
                    label="Merchant Name",
                    field_type="string",
                    required=False,
                    example="fraud_TechStore_Online",
                ),
                DomainFieldSpec(
                    name="city",
                    label="City",
                    field_type="string",
                    required=False,
                    example="Chicago",
                ),
                DomainFieldSpec(
                    name="state",
                    label="State / Region",
                    field_type="string",
                    required=False,
                    example="IL",
                ),
                DomainFieldSpec(
                    name="customer_age",
                    label="Customer Age",
                    field_type="number",
                    required=False,
                    default=35,
                    example=34,
                ),
                DomainFieldSpec(
                    name="lat",
                    label="Cardholder Latitude",
                    field_type="number",
                    required=False,
                    default=41.8781,
                    example=41.8781,
                ),
                DomainFieldSpec(
                    name="long",
                    label="Cardholder Longitude",
                    field_type="number",
                    required=False,
                    default=-87.6298,
                    example=-87.6298,
                ),
                DomainFieldSpec(
                    name="merch_lat",
                    label="Merchant Latitude",
                    field_type="number",
                    required=False,
                    default=41.8818,
                    example=25.7617,
                ),
                DomainFieldSpec(
                    name="merch_long",
                    label="Merchant Longitude",
                    field_type="number",
                    required=False,
                    default=-87.6231,
                    example=-80.1918,
                ),
            ),
        )

    def validate_and_normalize(self, payload: dict[str, Any]) -> NormalizedEvent:
        cc_num = require_non_empty_str(payload, "cc_num", "entity_id", "card_number")
        event_time = parse_event_datetime(
            payload.get("trans_date_trans_time") or payload.get("event_time")
        )
        amt = require_float(payload, "amt", "amount", min_value=0.01)
        category = require_non_empty_str(payload, "category")
        channel = optional_str(payload, "channel")
        if not channel:
            channel = "online" if category.endswith("_net") else "pos"

        city = optional_str(payload, "city")
        state = optional_str(payload, "state")
        location = optional_str(payload, "location")
        if not location:
            parts = [p for p in (city, state) if p]
            location = ", ".join(parts) if parts else None

        lat = optional_float(payload, "lat", "cust_lat", default=0.0)
        lon = optional_float(payload, "long", "cust_long", default=0.0)
        merch_lat = optional_float(payload, "merch_lat", default=lat)
        merch_long = optional_float(payload, "merch_long", default=lon)
        age = _compute_age_years(payload.get("dob"), event_time, payload.get("customer_age"))

        raw_gt = payload.get("is_fraud")
        gt = int(raw_gt) if raw_gt is not None and str(raw_gt).strip() != "" else None

        return NormalizedEvent(
            fraud_domain="card",
            raw_entity_id=cc_num,
            event_time=event_time,
            amount=round(amt, 4),
            currency="USD",
            channel=channel,
            location=location,
            external_event_id=optional_str(payload, "trans_num", "external_event_id"),
            ground_truth_is_fraud=gt,
            attributes={
                "cc_num": cc_num,
                "category": category,
                "merchant": optional_str(payload, "merchant"),
                "city": city,
                "state": state,
                "customer_age": age,
                "lat": lat,
                "long": lon,
                "merch_lat": merch_lat,
                "merch_long": merch_long,
            },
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
        return build_card_feature_row(event, velocity)

    def extract_batch_features(
        self,
        df: pd.DataFrame,
        fallback_avg_amount: float | None = None,
        tracker: ChronologicalHistoryTracker | None = None,
    ) -> tuple[pd.DataFrame, ChronologicalHistoryTracker]:
        """Compute chronological leak-free features across a sorted Sparkov DataFrame."""
        hist = tracker or ChronologicalHistoryTracker()
        fallback = (
            self.default_fallback_avg
            if fallback_avg_amount is None
            else float(fallback_avg_amount)
        )
        ordered = df.copy()
        ordered["_dt"] = pd.to_datetime(ordered["trans_date_trans_time"], utc=True)
        ordered = ordered.sort_values("_dt", kind="mergesort")

        rows: list[dict[str, float | int | str]] = []
        # Pre-extract arrays for fast iteration over 1M+ rows while invoking shared builder
        cc_vals = ordered["cc_num"].astype(str).tolist()
        dt_vals = ordered["_dt"].tolist()
        amt_vals = ordered["amt"].astype(float).tolist()
        cat_vals = ordered["category"].astype(str).tolist()
        lat_vals = ordered["lat"].astype(float).tolist() if "lat" in ordered else [0.0] * len(ordered)
        lon_vals = ordered["long"].astype(float).tolist() if "long" in ordered else [0.0] * len(ordered)
        mlat_vals = ordered["merch_lat"].astype(float).tolist() if "merch_lat" in ordered else lat_vals
        mlon_vals = ordered["merch_long"].astype(float).tolist() if "merch_long" in ordered else lon_vals

        if "customer_age" in ordered:
            ages = ordered["customer_age"].astype(float).tolist()
        elif "dob" in ordered:
            dob_dt = pd.to_datetime(ordered["dob"], utc=True, errors="coerce")
            ages = (
                ((ordered["_dt"] - dob_dt).dt.days.fillna(35 * 365) / 365.25)
                .clip(18.0, 110.0)
                .round(2)
                .tolist()
            )
        else:
            ages = [35.0] * len(ordered)

        for idx in range(len(ordered)):
            cc = cc_vals[idx]
            dt = dt_vals[idx]
            amt = amt_vals[idx]
            cat = cat_vals[idx]
            vel = hist.query_and_stage(cc, dt, amt, fallback_avg_amount=fallback)
            evt = NormalizedEvent(
                fraud_domain="card",
                raw_entity_id=cc,
                event_time=dt,
                amount=amt,
                currency="USD",
                channel="online" if cat.endswith("_net") else "pos",
                location=None,
                attributes={
                    "category": cat,
                    "customer_age": ages[idx],
                    "lat": lat_vals[idx],
                    "long": lon_vals[idx],
                    "merch_lat": mlat_vals[idx],
                    "merch_long": mlon_vals[idx],
                },
            )
            rows.append(build_card_feature_row(evt, vel))

        return pd.DataFrame(rows, index=ordered.index)[CARD_FEATURE_COLUMNS], hist

    def evaluate_rules(
        self,
        event: NormalizedEvent,
        features: dict[str, float | int | str],
    ) -> list[RuleCheckResult]:
        rules: list[RuleCheckResult] = []
        tx_1h = float(features.get("tx_count_1h", 0.0))
        burst = check_velocity_burst(tx_1h, threshold_count=3, entity_noun="card transactions")
        if burst:
            rules.append(burst)

        past_avg = float(features.get("card_past_avg_amt", 0.0))
        ratio = float(features.get("amt_to_avg_ratio", 1.0))
        prior_total = 1.0 if float(features.get("tx_count_24h", 0.0)) > 0 or past_avg != self.default_fallback_avg else 0.0
        spike = check_amount_spike(
            event.amount,
            past_avg=past_avg,
            amt_to_avg_ratio=ratio,
            prior_count_total=prior_total,
            ratio_threshold=4.0,
            min_amount=150.0,
        )
        if spike:
            rules.append(spike)

        dist_km = float(features.get("distance_km", 0.0))
        amt = float(features.get("amount", 0.0))
        if dist_km >= 100.0 and amt >= 300.0:
            rules.append(
                RuleCheckResult(
                    rule_id="geo_distance_anomaly",
                    label="Cardholder-merchant distance spike",
                    risk_boost=0.25 if dist_km < 500.0 else 0.35,
                    detail=f"Merchant is {dist_km:.1f} km from cardholder home for ${amt:,.2f} spend.",
                )
            )

        if int(features.get("is_night", 0)) == 1 and str(features.get("category", "")).endswith("_net") and amt >= 250.0:
            rules.append(
                RuleCheckResult(
                    rule_id="night_online_high_value",
                    label="Late-night online card-not-present spend",
                    risk_boost=0.20,
                    detail=f"Online category '{features['category']}' at {int(features['hour']):02d}:00 UTC for ${amt:,.2f}.",
                )
            )

        return rules
