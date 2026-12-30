"""E-commerce / Online Order fraud domain plugin."""

from __future__ import annotations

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
    parse_flag,
    require_float,
    require_non_empty_str,
)
from ml.rules_common import check_amount_spike, check_velocity_burst

ECOM_FEATURE_COLUMNS = [
    "amount",
    "quantity",
    "unit_price",
    "payment_method",
    "product_category",
    "device_used",
    "customer_age",
    "account_age_days",
    "hour",
    "day_of_week",
    "is_night",
    "address_mismatch",
    "is_new_account",
    "tx_count_1h",
    "spend_1h",
    "tx_count_24h",
    "spend_24h",
    "amt_to_avg_ratio",
]


def _normalize_addr(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def build_ecommerce_feature_row(
    event: NormalizedEvent,
    velocity: dict[str, float | str],
) -> dict[str, float | int | str]:
    """Single deterministic feature constructor for e-commerce orders."""
    attrs = event.attributes
    evt_utc = ensure_utc(event.event_time)
    hour = evt_utc.hour
    day_of_week = evt_utc.weekday()
    is_night = 1 if (hour < 6 or hour >= 22) else 0

    amt = float(event.amount or 0.0)
    qty = max(1, int(float(attrs.get("quantity", 1))))
    acct_days = max(0, int(float(attrs.get("account_age_days", 180))))

    if "address_mismatch" in attrs and attrs["address_mismatch"] is not None:
        mismatch = int(attrs["address_mismatch"])
    else:
        ship = _normalize_addr(attrs.get("shipping_address"))
        bill = _normalize_addr(attrs.get("billing_address"))
        mismatch = 1 if (ship and bill and ship != bill) else 0

    return {
        "amount": amt,
        "quantity": int(qty),
        "unit_price": round(amt / qty, 4),
        "payment_method": str(attrs.get("payment_method", "credit card")).lower(),
        "product_category": str(attrs.get("product_category", "electronics")).lower(),
        "device_used": str(attrs.get("device_used", "desktop")).lower(),
        "customer_age": float(attrs.get("customer_age", 34.0)),
        "account_age_days": int(acct_days),
        "hour": int(hour),
        "day_of_week": int(day_of_week),
        "is_night": int(is_night),
        "address_mismatch": int(mismatch),
        "is_new_account": 1 if acct_days <= 30 else 0,
        "tx_count_1h": float(velocity["tx_count_1h"]),
        "spend_1h": float(velocity["spend_1h"]),
        "tx_count_24h": float(velocity["tx_count_24h"]),
        "spend_24h": float(velocity["spend_24h"]),
        "amt_to_avg_ratio": float(velocity["amt_to_avg_ratio"]),
    }


class EcommerceFraudPlugin(FraudDomainPlugin):
    """Fraud detection plugin for online retail orders and checkout anomalies."""

    default_fallback_avg: float = 160.0

    @property
    def metadata(self) -> DomainMetadata:
        return DomainMetadata(
            domain_id="ecommerce",
            display_name="E-commerce Order",
            description="Hidden pending stronger order-level dataset signals.",
            entity_label="Customer ID / Email",
            supports_amount=True,
            default_currency="USD",
            default_review_threshold=0.35,
            default_block_threshold=0.75,
            maturity="hidden",
            scoring_mode="ml_plus_rules",
            visible_in_ui=False,
            recommended_dataset="data/ecommerce/Fraudulent_E-Commerce_Transaction_Data.csv",
            fields=(
                DomainFieldSpec(
                    name="customer_id",
                    label="Customer ID / Email",
                    field_type="string",
                    required=True,
                    sensitive=True,
                    example="cust_8ca9f102",
                ),
                DomainFieldSpec(
                    name="transaction_date",
                    label="Order Timestamp (UTC)",
                    field_type="datetime",
                    required=True,
                    example="2026-12-30T03:10:00Z",
                ),
                DomainFieldSpec(
                    name="transaction_amount",
                    label="Order Amount (USD)",
                    field_type="number",
                    required=True,
                    example=890.00,
                ),
                DomainFieldSpec(
                    name="quantity",
                    label="Quantity",
                    field_type="integer",
                    required=False,
                    default=1,
                    example=2,
                ),
                DomainFieldSpec(
                    name="payment_method",
                    label="Payment Method",
                    field_type="select",
                    required=True,
                    options=("credit card", "debit card", "PayPal", "bank transfer"),
                    default="credit card",
                    example="credit card",
                ),
                DomainFieldSpec(
                    name="product_category",
                    label="Product Category",
                    field_type="select",
                    required=True,
                    options=(
                        "electronics",
                        "clothing",
                        "home & garden",
                        "health & beauty",
                        "toys & games",
                    ),
                    default="electronics",
                    example="electronics",
                ),
                DomainFieldSpec(
                    name="device_used",
                    label="Device Used",
                    field_type="select",
                    required=False,
                    options=("desktop", "mobile", "tablet"),
                    default="desktop",
                    example="mobile",
                ),
                DomainFieldSpec(
                    name="account_age_days",
                    label="Account Age (Days)",
                    field_type="integer",
                    required=False,
                    default=180,
                    example=6,
                ),
                DomainFieldSpec(
                    name="customer_age",
                    label="Customer Age",
                    field_type="number",
                    required=False,
                    default=34,
                    example=29,
                ),
                DomainFieldSpec(
                    name="address_mismatch",
                    label="Shipping / Billing Mismatch",
                    field_type="boolean",
                    required=False,
                    default=False,
                    example=True,
                ),
                DomainFieldSpec(
                    name="customer_location",
                    label="Customer Location",
                    field_type="string",
                    required=False,
                    example="Austin, US",
                ),
            ),
        )

    def validate_and_normalize(self, payload: dict[str, Any]) -> NormalizedEvent:
        cust = require_non_empty_str(payload, "customer_id", "Customer ID", "entity_id")
        event_time = parse_event_datetime(
            payload.get("transaction_date")
            or payload.get("Transaction Date")
            or payload.get("event_time")
        )
        amt = require_float(
            payload, "transaction_amount", "Transaction Amount", "amount", min_value=0.01
        )
        payment_method = optional_str(
            payload, "payment_method", "Payment Method", default="credit card"
        )
        product_category = optional_str(
            payload, "product_category", "Product Category", default="electronics"
        )
        device_used = optional_str(payload, "device_used", "Device Used", default="desktop")
        location = optional_str(payload, "customer_location", "Customer Location", "location")

        mismatch_explicit = payload.get("address_mismatch")
        ship = payload.get("shipping_address") or payload.get("Shipping Address")
        bill = payload.get("billing_address") or payload.get("Billing Address")
        if mismatch_explicit is not None and str(mismatch_explicit).strip() != "":
            mismatch = parse_flag(mismatch_explicit)
        elif ship is not None and bill is not None:
            mismatch = 1 if _normalize_addr(ship) != _normalize_addr(bill) else 0
        else:
            mismatch = 0

        raw_gt = payload.get("Is Fraudulent", payload.get("is_fraud"))
        gt = int(raw_gt) if raw_gt is not None and str(raw_gt).strip() != "" else None

        return NormalizedEvent(
            fraud_domain="ecommerce",
            raw_entity_id=cust,
            event_time=event_time,
            amount=round(amt, 4),
            currency="USD",
            channel=f"{device_used} / {payment_method}",
            location=location,
            external_event_id=optional_str(payload, "transaction_id", "Transaction ID", "external_event_id"),
            ground_truth_is_fraud=gt,
            attributes={
                "customer_id": cust,
                "quantity": int(optional_float(payload, "quantity", "Quantity", default=1)),
                "payment_method": payment_method,
                "product_category": product_category,
                "device_used": device_used,
                "customer_age": optional_float(payload, "customer_age", "Customer Age", default=34.0),
                "account_age_days": int(
                    optional_float(payload, "account_age_days", "Account Age Days", default=180.0)
                ),
                "address_mismatch": mismatch,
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
        return build_ecommerce_feature_row(event, velocity)

    def extract_batch_features(
        self,
        df: pd.DataFrame,
        fallback_avg_amount: float | None = None,
        tracker: ChronologicalHistoryTracker | None = None,
    ) -> tuple[pd.DataFrame, ChronologicalHistoryTracker]:
        """Compute chronological leak-free features across an e-commerce DataFrame."""
        hist = tracker or ChronologicalHistoryTracker()
        fallback = (
            self.default_fallback_avg
            if fallback_avg_amount is None
            else float(fallback_avg_amount)
        )
        ordered = df.copy()
        ordered["_dt"] = pd.to_datetime(ordered["Transaction Date"], utc=True)
        ordered = ordered.sort_values("_dt", kind="mergesort")

        custs = ordered["Customer ID"].astype(str).tolist()
        dts = ordered["_dt"].tolist()
        amts = ordered["Transaction Amount"].astype(float).tolist()
        qtys = ordered["Quantity"].astype(int).tolist()
        pms = ordered["Payment Method"].astype(str).tolist()
        cats = ordered["Product Category"].astype(str).tolist()
        devs = ordered["Device Used"].astype(str).tolist()
        c_ages = ordered["Customer Age"].astype(float).tolist()
        a_days = ordered["Account Age Days"].astype(int).tolist()
        mismatches = (
            ordered["Shipping Address"].astype(str).str.strip().str.lower()
            != ordered["Billing Address"].astype(str).str.strip().str.lower()
        ).astype(int).tolist()

        rows: list[dict[str, float | int | str]] = []
        for idx in range(len(ordered)):
            cid = custs[idx]
            dt = dts[idx]
            amt = amts[idx]
            vel = hist.query_and_stage(cid, dt, amt, fallback_avg_amount=fallback)
            evt = NormalizedEvent(
                fraud_domain="ecommerce",
                raw_entity_id=cid,
                event_time=dt,
                amount=amt,
                currency="USD",
                channel=f"{devs[idx]} / {pms[idx]}",
                location=None,
                attributes={
                    "quantity": qtys[idx],
                    "payment_method": pms[idx],
                    "product_category": cats[idx],
                    "device_used": devs[idx],
                    "customer_age": c_ages[idx],
                    "account_age_days": a_days[idx],
                    "address_mismatch": mismatches[idx],
                },
            )
            rows.append(build_ecommerce_feature_row(evt, vel))

        return pd.DataFrame(rows, index=ordered.index)[ECOM_FEATURE_COLUMNS], hist

    def evaluate_rules(
        self,
        event: NormalizedEvent,
        features: dict[str, float | int | str],
    ) -> list[RuleCheckResult]:
        rules: list[RuleCheckResult] = []
        amt = float(features.get("amount", 0.0))
        acct_days = int(features.get("account_age_days", 180))

        if int(features.get("address_mismatch", 0)) == 1 and amt >= 250.0:
            rules.append(
                RuleCheckResult(
                    rule_id="shipping_billing_mismatch",
                    label="Shipping & billing address mismatch",
                    risk_boost=0.25,
                    detail=f"Order for ${amt:,.2f} ships to an address different from billing.",
                )
            )

        if acct_days <= 14 and amt >= 400.0:
            rules.append(
                RuleCheckResult(
                    rule_id="new_account_high_order",
                    label="New account high-ticket order",
                    risk_boost=0.30,
                    detail=f"Account is {acct_days} days old placing a ${amt:,.2f} order.",
                )
            )

        if int(features.get("is_night", 0)) == 1 and amt >= 500.0:
            rules.append(
                RuleCheckResult(
                    rule_id="night_high_ticket_order",
                    label="Off-hours high-value checkout",
                    risk_boost=0.20,
                    detail=f"Order placed at {int(features['hour']):02d}:00 UTC for ${amt:,.2f}.",
                )
            )

        burst = check_velocity_burst(
            float(features.get("tx_count_1h", 0.0)),
            threshold_count=3,
            entity_noun="orders",
        )
        if burst:
            rules.append(burst)

        spike = check_amount_spike(
            event.amount,
            past_avg=amt / max(float(features.get("amt_to_avg_ratio", 1.0)), 1e-6),
            amt_to_avg_ratio=float(features.get("amt_to_avg_ratio", 1.0)),
            prior_count_total=1.0 if float(features.get("tx_count_24h", 0.0)) > 0 else 0.0,
            ratio_threshold=3.5,
            min_amount=200.0,
        )
        if spike:
            rules.append(spike)

        return rules
