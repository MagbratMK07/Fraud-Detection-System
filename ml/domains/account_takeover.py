"""Account Takeover / Login Fraud domain plugin (non-monetary event scoring)."""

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
    require_non_empty_str,
)
from ml.rules_common import check_velocity_burst

ATO_FEATURE_COLUMNS = [
    "hour",
    "day_of_week",
    "is_night",
    "country",
    "device_type",
    "operating_system",
    "browser",
    "login_success",
    "failed_attempts",
    "vpn_used",
    "new_device",
    "login_attempts_1h",
    "login_attempts_24h",
    "country_changed_since_last",
]


def build_ato_feature_row(
    event: NormalizedEvent,
    velocity: dict[str, float | str],
) -> dict[str, float | int | str]:
    """Single deterministic feature constructor for login / ATO events.

    Note: synthetic dataset 'risk_score' is intentionally excluded to prevent label leakage.
    """
    attrs = event.attributes
    evt_utc = ensure_utc(event.event_time)
    hour = evt_utc.hour
    day_of_week = evt_utc.weekday()
    is_night = 1 if (hour < 6 or hour >= 22) else 0

    country = str(attrs.get("country") or event.location or "Unknown")
    last_loc = str(velocity.get("last_location") or "")
    country_changed = 1 if (last_loc and country and last_loc.lower() != country.lower()) else 0

    return {
        "hour": int(hour),
        "day_of_week": int(day_of_week),
        "is_night": int(is_night),
        "country": country,
        "device_type": str(attrs.get("device_type", "Desktop")),
        "operating_system": str(attrs.get("operating_system", "Windows")),
        "browser": str(attrs.get("browser", "Chrome")),
        "login_success": int(attrs.get("login_success", 1)),
        "failed_attempts": int(attrs.get("failed_attempts", 0)),
        "vpn_used": int(attrs.get("vpn_used", 0)),
        "new_device": int(attrs.get("new_device", 0)),
        "login_attempts_1h": float(velocity["tx_count_1h"]),
        "login_attempts_24h": float(velocity["tx_count_24h"]),
        "country_changed_since_last": int(country_changed),
    }


class AccountTakeoverFraudPlugin(FraudDomainPlugin):
    """Non-monetary fraud detection plugin for login anomalies & account takeovers."""

    default_fallback_avg: float = 0.0

    @property
    def metadata(self) -> DomainMetadata:
        return DomainMetadata(
            domain_id="account_takeover",
            display_name="Account Takeover / Login (Rules)",
            description="Deterministic rule-based login screening (VPN/proxy, new device, failed bursts, geo shifts — no ML).",
            entity_label="User ID / Email",
            supports_amount=False,
            default_currency="",
            default_review_threshold=0.25,
            default_block_threshold=0.55,
            maturity="rules_only",
            scoring_mode="rules_only",
            visible_in_ui=True,
            recommended_dataset="Rule-based (audited on data/account_takeover/login_anomaly_dataset.csv)",
            fields=(
                DomainFieldSpec(
                    name="user_id",
                    label="User ID / Email",
                    field_type="string",
                    required=True,
                    sensitive=True,
                    example="a.sharma@fintech.io",
                ),
                DomainFieldSpec(
                    name="timestamp",
                    label="Login Timestamp (UTC)",
                    field_type="datetime",
                    required=True,
                    example="2026-12-30T02:45:00Z",
                ),
                DomainFieldSpec(
                    name="country",
                    label="Country / Region",
                    field_type="string",
                    required=True,
                    example="Germany",
                ),
                DomainFieldSpec(
                    name="device_type",
                    label="Device Type",
                    field_type="select",
                    required=True,
                    options=("Desktop", "Mobile", "Tablet"),
                    default="Desktop",
                    example="Desktop",
                ),
                DomainFieldSpec(
                    name="operating_system",
                    label="Operating System",
                    field_type="select",
                    required=False,
                    options=("Windows", "macOS", "Linux", "iOS", "Android"),
                    default="Linux",
                    example="Linux",
                ),
                DomainFieldSpec(
                    name="browser",
                    label="Browser",
                    field_type="select",
                    required=False,
                    options=("Chrome", "Safari", "Firefox", "Edge"),
                    default="Firefox",
                    example="Firefox",
                ),
                DomainFieldSpec(
                    name="login_success",
                    label="Login Succeeded",
                    field_type="boolean",
                    required=False,
                    default=True,
                    example=True,
                ),
                DomainFieldSpec(
                    name="failed_attempts",
                    label="Recent Failed Attempts",
                    field_type="integer",
                    required=False,
                    default=0,
                    example=6,
                ),
                DomainFieldSpec(
                    name="vpn_used",
                    label="VPN / Proxy Detected",
                    field_type="boolean",
                    required=False,
                    default=False,
                    example=True,
                ),
                DomainFieldSpec(
                    name="new_device",
                    label="Unrecognized New Device",
                    field_type="boolean",
                    required=False,
                    default=False,
                    example=True,
                ),
            ),
        )

    def validate_and_normalize(self, payload: dict[str, Any]) -> NormalizedEvent:
        user_id = require_non_empty_str(payload, "user_id", "username", "email", "entity_id")
        event_time = parse_event_datetime(payload.get("timestamp") or payload.get("event_time"))
        country = optional_str(payload, "country", "location", default="Unknown") or "Unknown"
        device_type = optional_str(payload, "device_type", "channel", default="Desktop") or "Desktop"
        os_name = optional_str(payload, "operating_system", default="Windows") or "Windows"
        browser = optional_str(payload, "browser", default="Chrome") or "Chrome"

        login_success = parse_flag(payload.get("login_success"), default=1)
        failed_attempts = max(0, int(optional_float(payload, "failed_attempts", default=0.0)))
        vpn_used = parse_flag(payload.get("vpn_used"), default=0)
        new_device = parse_flag(payload.get("new_device"), default=0)

        raw_gt = payload.get("anomaly", payload.get("is_fraud"))
        gt = int(raw_gt) if raw_gt is not None and str(raw_gt).strip() != "" else None

        return NormalizedEvent(
            fraud_domain="account_takeover",
            raw_entity_id=user_id,
            event_time=event_time,
            amount=None,
            currency=None,
            channel=f"{device_type} / {browser}",
            location=country,
            external_event_id=optional_str(payload, "external_event_id"),
            ground_truth_is_fraud=gt,
            attributes={
                "user_id": user_id,
                "country": country,
                "device_type": device_type,
                "operating_system": os_name,
                "browser": browser,
                "login_success": login_success,
                "failed_attempts": failed_attempts,
                "vpn_used": vpn_used,
                "new_device": new_device,
            },
        )

    def extract_features(
        self,
        event: NormalizedEvent,
        prior_events: list[PriorEventRecord],
        fallback_avg_amount: float | None = None,
    ) -> dict[str, float | int | str]:
        velocity = compute_strict_prior_velocity(
            event.event_time,
            None,
            prior_events,
            fallback_avg_amount=0.0,
        )
        return build_ato_feature_row(event, velocity)

    def extract_batch_features(
        self,
        df: pd.DataFrame,
        fallback_avg_amount: float | None = None,
        tracker: ChronologicalHistoryTracker | None = None,
    ) -> tuple[pd.DataFrame, ChronologicalHistoryTracker]:
        """Compute chronological leak-free features across login anomaly rows."""
        hist = tracker or ChronologicalHistoryTracker()
        ordered = df.copy()
        ordered["_dt"] = pd.to_datetime(ordered["timestamp"], utc=True)
        ordered = ordered.sort_values("_dt", kind="mergesort")

        users = ordered["user_id"].astype(str).tolist()
        dts = ordered["_dt"].tolist()
        countries = ordered["country"].astype(str).tolist()
        devices = ordered["device_type"].astype(str).tolist()
        oses = ordered["operating_system"].astype(str).tolist()
        browsers = ordered["browser"].astype(str).tolist()
        successes = ordered["login_success"].astype(int).tolist()
        faileds = ordered["failed_attempts"].astype(int).tolist()
        vpns = ordered["vpn_used"].astype(int).tolist()
        new_devs = ordered["new_device"].astype(int).tolist()

        rows: list[dict[str, float | int | str]] = []
        for idx in range(len(ordered)):
            uid = users[idx]
            dt = dts[idx]
            ctry = countries[idx]
            vel = hist.query_and_stage(uid, dt, None, location=ctry, fallback_avg_amount=0.0)
            evt = NormalizedEvent(
                fraud_domain="account_takeover",
                raw_entity_id=uid,
                event_time=dt,
                amount=None,
                currency=None,
                channel=f"{devices[idx]} / {browsers[idx]}",
                location=ctry,
                attributes={
                    "country": ctry,
                    "device_type": devices[idx],
                    "operating_system": oses[idx],
                    "browser": browsers[idx],
                    "login_success": successes[idx],
                    "failed_attempts": faileds[idx],
                    "vpn_used": vpns[idx],
                    "new_device": new_devs[idx],
                },
            )
            rows.append(build_ato_feature_row(evt, vel))

        return pd.DataFrame(rows, index=ordered.index)[ATO_FEATURE_COLUMNS], hist

    def evaluate_rules(
        self,
        event: NormalizedEvent,
        features: dict[str, float | int | str],
    ) -> list[RuleCheckResult]:
        rules: list[RuleCheckResult] = []
        vpn = int(features.get("vpn_used", 0))
        new_dev = int(features.get("new_device", 0))
        failed = int(features.get("failed_attempts", 0))
        login_ok = int(features.get("login_success", 1))

        if vpn == 1 and new_dev == 1:
            rules.append(
                RuleCheckResult(
                    rule_id="vpn_new_device",
                    label="VPN/proxy + unrecognized device",
                    risk_boost=0.40,
                    detail="Login originated from a VPN/proxy endpoint on a never-seen device.",
                )
            )
        elif vpn == 1:
            rules.append(
                RuleCheckResult(
                    rule_id="vpn_login",
                    label="VPN/proxy network detected",
                    risk_boost=0.15,
                    detail="Session IP matched known VPN or anonymizing proxy indicator (needs corroboration to trigger Review).",
                )
            )
        elif new_dev == 1:
            rules.append(
                RuleCheckResult(
                    rule_id="new_device_login",
                    label="Unrecognized device fingerprint",
                    risk_boost=0.25,
                    detail="Authentication attempted from a device not previously linked to this account.",
                )
            )

        if failed >= 4:
            rules.append(
                RuleCheckResult(
                    rule_id="credential_stuffing_attempts",
                    label="Repeated failed login burst",
                    risk_boost=0.35 if failed >= 6 else 0.25,
                    detail=f"{failed} recent failed login attempts recorded prior to event.",
                )
            )

        if login_ok == 0 and failed >= 3:
            rules.append(
                RuleCheckResult(
                    rule_id="failed_auth_lockout_risk",
                    label="Rejected authentication attempt",
                    risk_boost=0.20,
                    detail="Login failed after multiple prior invalid attempts.",
                )
            )

        if int(features.get("country_changed_since_last", 0)) == 1:
            rules.append(
                RuleCheckResult(
                    rule_id="geo_country_shift",
                    label="Country change since last login",
                    risk_boost=0.25,
                    detail=f"Login country '{features.get('country')}' differs from previous session location.",
                )
            )

        burst = check_velocity_burst(
            float(features.get("login_attempts_1h", 0.0)),
            threshold_count=4,
            risk_boost=0.25,
            entity_noun="login attempts",
        )
        if burst:
            rules.append(burst)

        return rules
