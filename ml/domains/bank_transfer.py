"""Bank Transfer fraud domain plugin (Experimental, PaySim)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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
    ensure_utc,
    optional_float,
    optional_str,
    parse_event_datetime,
    require_float,
    require_non_empty_str,
)

TRANSFER_TYPES = ("TRANSFER", "CASH_OUT", "PAYMENT", "DEBIT", "CASH_IN")
PAYSIM_BASE_EPOCH = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

# History velocity features (tx_count_1h/24h, spend_1h/24h, amt_to_avg_ratio) were removed
# because 6,353,307 of 6,362,620 origin accounts in PaySim appear only once (always zero).
BANK_TRANSFER_FEATURE_COLUMNS = [
    "amount",
    "transfer_type",
    "hour",
    "day_of_week",
    "is_night",
    "oldbalance_org",
    "oldbalance_dest",
    "dest_is_merchant",
    "amt_to_oldbalance_ratio",
    "is_full_drain_attempt",
    "zero_balance_origin",
]


def build_bank_transfer_feature_row(event: NormalizedEvent) -> dict[str, float | int | str]:
    """Single deterministic feature constructor using ONLY pre-transaction state."""
    attrs = event.attributes
    evt_utc = ensure_utc(event.event_time)
    hour = evt_utc.hour
    day_of_week = evt_utc.weekday()
    is_night = 1 if (hour < 6 or hour >= 22) else 0

    amt = float(event.amount or 0.0)
    old_org = max(0.0, float(attrs.get("oldbalance_org", 0.0)))
    old_dest = max(0.0, float(attrs.get("oldbalance_dest", 0.0)))
    dest_id = str(attrs.get("dest_account", ""))
    dest_is_merchant = 1 if dest_id.upper().startswith("M") else 0

    amt_to_bal = amt / old_org if old_org > 0.0 else (1.0 if amt > 0.0 else 0.0)
    is_full_drain = 1 if (old_org > 0.0 and amt >= 0.95 * old_org) else 0
    zero_bal_origin = 1 if (old_org == 0.0 and amt > 0.0) else 0

    return {
        "amount": amt,
        "transfer_type": str(event.channel or "TRANSFER").upper(),
        "hour": int(hour),
        "day_of_week": int(day_of_week),
        "is_night": int(is_night),
        "oldbalance_org": old_org,
        "oldbalance_dest": old_dest,
        "dest_is_merchant": int(dest_is_merchant),
        "amt_to_oldbalance_ratio": round(min(amt_to_bal, 100.0), 4),
        "is_full_drain_attempt": int(is_full_drain),
        "zero_balance_origin": int(zero_bal_origin),
    }


class BankTransferFraudPlugin(FraudDomainPlugin):
    """Experimental fraud detection plugin for account-to-account bank transfers and cash-outs.

    Leakage note: post-transaction balances (newbalanceOrig/newbalanceDest) are never
    used because PaySim annuls fraudulent balances after the event.
    """

    default_fallback_avg: float = 5000.0

    @property
    def metadata(self) -> DomainMetadata:
        return DomainMetadata(
            domain_id="bank_transfer",
            display_name="Bank Transfer (Experimental)",
            description="Experimental account-to-account transfer & cash-out screening trained on PaySim.",
            entity_label="Origin Account ID",
            supports_amount=True,
            default_currency="USD",
            default_review_threshold=0.20,
            default_block_threshold=0.75,
            maturity="experimental",
            scoring_mode="ml_plus_rules",
            visible_in_ui=True,
            recommended_dataset="data/bank_transfer/PS_20174392719_1491204439457_log.csv (PaySim)",
            fields=(
                DomainFieldSpec(
                    name="origin_account",
                    label="Origin Account ID",
                    field_type="string",
                    required=True,
                    sensitive=True,
                    example="C1231006815",
                ),
                DomainFieldSpec(
                    name="event_time",
                    label="Transfer Timestamp (UTC)",
                    field_type="datetime",
                    required=True,
                    example="2026-12-30T14:20:00Z",
                ),
                DomainFieldSpec(
                    name="amount",
                    label="Transfer Amount",
                    field_type="number",
                    required=True,
                    example=181000.00,
                ),
                DomainFieldSpec(
                    name="transfer_type",
                    label="Transfer Type / Rail",
                    field_type="select",
                    required=True,
                    options=TRANSFER_TYPES,
                    default="TRANSFER",
                    example="TRANSFER",
                ),
                DomainFieldSpec(
                    name="oldbalance_org",
                    label="Origin Balance Before Transfer",
                    field_type="number",
                    required=False,
                    default=181000.00,
                    example=181000.00,
                ),
                DomainFieldSpec(
                    name="dest_account",
                    label="Destination Account / Merchant",
                    field_type="string",
                    required=False,
                    sensitive=True,
                    example="C1666544295",
                ),
                DomainFieldSpec(
                    name="oldbalance_dest",
                    label="Destination Balance Before Transfer",
                    field_type="number",
                    required=False,
                    default=0.0,
                    example=0.0,
                ),
                DomainFieldSpec(
                    name="location",
                    label="Corridor / City",
                    field_type="string",
                    required=False,
                    example="Mumbai, IN",
                ),
            ),
        )

    def validate_and_normalize(self, payload: dict[str, Any]) -> NormalizedEvent:
        origin = require_non_empty_str(
            payload, "origin_account", "nameOrig", "entity_id"
        )
        if payload.get("event_time") is not None:
            event_time = parse_event_datetime(payload["event_time"])
        elif payload.get("step") is not None:
            event_time = PAYSIM_BASE_EPOCH + timedelta(hours=int(float(payload["step"])))
        else:
            raise ValueError("Missing required 'event_time' or PaySim 'step'.")

        amt = require_float(payload, "amount", "amt", min_value=0.01)
        tx_type = require_non_empty_str(
            payload, "transfer_type", "type", "channel", "payment_mode"
        ).upper()
        old_org = optional_float(payload, "oldbalance_org", "oldbalanceOrg", default=0.0)
        old_dest = optional_float(payload, "oldbalance_dest", "oldbalanceDest", default=0.0)
        dest_acc = optional_str(payload, "dest_account", "nameDest", default="") or ""
        location = optional_str(payload, "location", "device_location")

        raw_gt = payload.get("isFraud", payload.get("is_fraud"))
        gt = int(raw_gt) if raw_gt is not None and str(raw_gt).strip() != "" else None

        return NormalizedEvent(
            fraud_domain="bank_transfer",
            raw_entity_id=origin,
            event_time=event_time,
            amount=round(amt, 4),
            currency="USD",
            channel=tx_type,
            location=location,
            external_event_id=optional_str(payload, "external_event_id", "transaction_id"),
            ground_truth_is_fraud=gt,
            attributes={
                "origin_account": origin,
                "dest_account": dest_acc,
                "transfer_type": tx_type,
                "oldbalance_org": old_org,
                "oldbalance_dest": old_dest,
            },
        )

    def extract_features(
        self,
        event: NormalizedEvent,
        prior_events: list[PriorEventRecord],
        fallback_avg_amount: float | None = None,
    ) -> dict[str, float | int | str]:
        return build_bank_transfer_feature_row(event)

    def extract_batch_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute deterministic pre-transaction features across a sorted PaySim DataFrame."""
        ordered = df.sort_values("step", kind="mergesort")
        steps = ordered["step"].astype(int).tolist()
        origins = ordered["nameOrig"].astype(str).tolist()
        dests = ordered["nameDest"].astype(str).tolist()
        types = ordered["type"].astype(str).tolist()
        amts = ordered["amount"].astype(float).tolist()
        old_orgs = ordered["oldbalanceOrg"].astype(float).tolist()
        old_dests = ordered["oldbalanceDest"].astype(float).tolist()

        rows: list[dict[str, float | int | str]] = []
        for idx in range(len(ordered)):
            dt = PAYSIM_BASE_EPOCH + timedelta(hours=steps[idx])
            evt = NormalizedEvent(
                fraud_domain="bank_transfer",
                raw_entity_id=origins[idx],
                event_time=dt,
                amount=amts[idx],
                currency="USD",
                channel=types[idx],
                location=None,
                attributes={
                    "dest_account": dests[idx],
                    "oldbalance_org": old_orgs[idx],
                    "oldbalance_dest": old_dests[idx],
                },
            )
            rows.append(build_bank_transfer_feature_row(evt))

        return pd.DataFrame(rows, index=ordered.index)[BANK_TRANSFER_FEATURE_COLUMNS]

    def evaluate_rules(
        self,
        event: NormalizedEvent,
        features: dict[str, float | int | str],
    ) -> list[RuleCheckResult]:
        rules: list[RuleCheckResult] = []
        tx_type = str(features.get("transfer_type", "")).upper()
        amt = float(features.get("amount", 0.0))

        if int(features.get("is_full_drain_attempt", 0)) == 1 and tx_type in {"TRANSFER", "CASH_OUT"}:
            rules.append(
                RuleCheckResult(
                    rule_id="full_account_drain",
                    label="Full account balance drain attempt",
                    risk_boost=0.40,
                    detail=f"{tx_type} of {amt:,.2f} attempts to drain >=95% of pre-event balance ({float(features['oldbalance_org']):,.2f}).",
                )
            )

        if tx_type in {"TRANSFER", "CASH_OUT"} and amt >= 200000.0:
            rules.append(
                RuleCheckResult(
                    rule_id="large_transfer_threshold",
                    label="High-value transfer / cash-out rail",
                    risk_boost=0.25,
                    detail=f"{tx_type} amount {amt:,.2f} exceeds 200,000 review threshold.",
                )
            )

        if int(features.get("zero_balance_origin", 0)) == 1 and tx_type == "TRANSFER":
            rules.append(
                RuleCheckResult(
                    rule_id="zero_balance_origin",
                    label="Transfer from zero-balance origin",
                    risk_boost=0.15,
                    detail="Origin account shows 0.00 balance prior to outgoing transfer.",
                )
            )

        return rules
