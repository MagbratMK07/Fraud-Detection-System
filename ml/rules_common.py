"""Shared deterministic rule helpers reused across fraud domain plugins."""

from __future__ import annotations

from ml.domains.base import RuleCheckResult


def check_velocity_burst(
    count_1h: float,
    threshold_count: int = 3,
    risk_boost: float = 0.30,
    entity_noun: str = "events",
) -> RuleCheckResult | None:
    """Flag abnormal short-window burst activity for an entity."""
    if count_1h >= threshold_count:
        return RuleCheckResult(
            rule_id="velocity_burst_1h",
            label="High 1h velocity",
            risk_boost=risk_boost,
            detail=f"{int(count_1h)} prior {entity_noun} recorded in the past 1 hour (threshold >= {threshold_count}).",
        )
    return None


def check_amount_spike(
    amount: float | None,
    past_avg: float,
    amt_to_avg_ratio: float,
    prior_count_total: float,
    ratio_threshold: float = 4.0,
    min_amount: float = 100.0,
    risk_boost: float = 0.25,
) -> RuleCheckResult | None:
    """Flag unusual monetary spike relative to the entity's own historical average."""
    if amount is None or prior_count_total < 1 or past_avg <= 0.0:
        return None
    if amount >= min_amount and amt_to_avg_ratio >= ratio_threshold:
        return RuleCheckResult(
            rule_id="amount_spike_vs_avg",
            label="Amount spike vs entity baseline",
            risk_boost=risk_boost,
            detail=(
                f"Amount ({amount:.2f}) is {amt_to_avg_ratio:.1f}x higher than "
                f"entity's past average ({past_avg:.2f})."
            ),
        )
    return None
