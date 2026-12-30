"""Shared leak-free feature engineering helpers reused across all fraud domains."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from ml.domains.base import PriorEventRecord

EARTH_RADIUS_KM = 6371.0


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive or timezone-aware datetime to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_event_datetime(value: Any) -> datetime:
    """Parse datetime from ISO strings, Sparkov timestamps, Unix epochs, or datetime objects."""
    if isinstance(value, datetime):
        return ensure_utc(value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ValueError("event_time cannot be empty.")
        if raw.endswith("Z"):
            raw = f"{raw[:-1]}+00:00"
        try:
            return ensure_utc(datetime.fromisoformat(raw))
        except ValueError:
            pass
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M", "%Y-%m-%d"):
            try:
                return ensure_utc(datetime.strptime(raw, fmt))
            except ValueError:
                continue
    raise ValueError(f"Unsupported event_time format: {value!r}")


def require_non_empty_str(payload: dict[str, Any], *keys: str) -> str:
    """Return the first non-empty string value among candidate keys or raise ValueError."""
    for key in keys:
        val = payload.get(key)
        if val is not None and str(val).strip() != "":
            return str(val).strip()
    raise ValueError(f"Missing required field (expected one of: {', '.join(keys)}).")


def optional_str(payload: dict[str, Any], *keys: str, default: str | None = None) -> str | None:
    """Return first non-empty string among candidate keys, or default."""
    for key in keys:
        val = payload.get(key)
        if val is not None and str(val).strip() != "":
            return str(val).strip()
    return default


def require_float(
    payload: dict[str, Any],
    *keys: str,
    min_value: float | None = None,
) -> float:
    """Parse a required float from candidate keys with optional lower bound."""
    for key in keys:
        val = payload.get(key)
        if val is not None and str(val).strip() != "":
            try:
                num = float(val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid numeric value for '{key}': {val!r}") from exc
            if not math.isfinite(num):
                raise ValueError(f"Field '{key}' must be finite.")
            if min_value is not None and num < min_value:
                raise ValueError(f"Field '{key}' must be >= {min_value}.")
            return num
    raise ValueError(f"Missing required numeric field (expected one of: {', '.join(keys)}).")


def optional_float(
    payload: dict[str, Any],
    *keys: str,
    default: float = 0.0,
) -> float:
    """Parse an optional float from candidate keys, falling back to default."""
    for key in keys:
        val = payload.get(key)
        if val is not None and str(val).strip() != "":
            try:
                num = float(val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid numeric value for '{key}': {val!r}") from exc
            if math.isfinite(num):
                return num
    return default


def parse_flag(value: Any, default: int = 0) -> int:
    """Convert boolean/int/string indicator to 0 or 1."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return 1 if float(value) != 0.0 else 0
    norm = str(value).strip().lower()
    if norm in {"1", "true", "yes", "y", "t"}:
        return 1
    if norm in {"0", "false", "no", "n", "f"}:
        return 0
    raise ValueError(f"Invalid boolean flag value: {value!r}")


def haversine_km(
    lat1: float | None,
    lon1: float | None,
    lat2: float | None,
    lon2: float | None,
) -> float:
    """Compute great-circle distance in kilometers; return 0.0 when coordinates are missing."""
    if None in (lat1, lon1, lat2, lon2):
        return 0.0

    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    d_phi = math.radians(float(lat2) - float(lat1))
    d_lambda = math.radians(float(lon2) - float(lon1))

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_KM * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def compute_strict_prior_velocity(
    current_time: datetime,
    current_amount: float | None,
    prior_events: Iterable[PriorEventRecord],
    fallback_avg_amount: float = 0.0,
) -> dict[str, float]:
    """Compute 1h, 24h, and lifetime entity history strictly prior to current_time.

    Events at or after current_time are strictly ignored to prevent temporal leakage.
    """
    now_utc = ensure_utc(current_time)
    cutoff_1h = now_utc - timedelta(hours=1)
    cutoff_24h = now_utc - timedelta(hours=24)

    count_1h = 0
    spend_1h = 0.0
    count_24h = 0
    spend_24h = 0.0
    past_amounts: list[float] = []
    last_location: str | None = None
    last_ts: datetime | None = None

    for prior in prior_events:
        prior_ts = ensure_utc(prior.event_time)
        if prior_ts >= now_utc:
            continue

        if last_ts is None or prior_ts >= last_ts:
            last_ts = prior_ts
            last_location = prior.location

        amt = float(prior.amount) if prior.amount is not None else 0.0
        if prior.amount is not None:
            past_amounts.append(amt)

        if prior_ts >= cutoff_24h:
            count_24h += 1
            spend_24h += amt
            if prior_ts >= cutoff_1h:
                count_1h += 1
                spend_1h += amt

    past_avg = (
        sum(past_amounts) / len(past_amounts)
        if past_amounts
        else float(fallback_avg_amount)
    )
    cur_amt = float(current_amount) if current_amount is not None else 0.0
    amt_ratio = cur_amt / past_avg if past_avg > 0.0 and current_amount is not None else 1.0

    return {
        "prior_count_total": float(len(past_amounts)),
        "tx_count_1h": float(count_1h),
        "spend_1h": round(spend_1h, 4),
        "tx_count_24h": float(count_24h),
        "spend_24h": round(spend_24h, 4),
        "entity_past_avg_amt": round(past_avg, 4),
        "amt_to_avg_ratio": round(amt_ratio, 4),
        "last_location": last_location or "",
    }


class ChronologicalHistoryTracker:
    """O(1)-amortized chronological sliding-window history matching compute_strict_prior_velocity."""

    def __init__(self) -> None:
        self._q24: dict[str, deque[tuple[datetime, float]]] = defaultdict(deque)
        self._q1: dict[str, deque[tuple[datetime, float]]] = defaultdict(deque)
        self._sum24: dict[str, float] = defaultdict(float)
        self._sum1: dict[str, float] = defaultdict(float)
        self._total_count: dict[str, int] = defaultdict(int)
        self._total_sum: dict[str, float] = defaultdict(float)
        self._last_location: dict[str, str] = {}
        self._pending_ts: datetime | None = None
        self._pending_records: list[tuple[str, datetime, float | None, str | None]] = []

    def _flush_pending_before(self, current_time: datetime) -> None:
        if self._pending_ts is not None and current_time > self._pending_ts:
            for ent, ts, amt, loc in self._pending_records:
                val = float(amt) if amt is not None else 0.0
                self._q24[ent].append((ts, val))
                self._sum24[ent] += val
                self._q1[ent].append((ts, val))
                self._sum1[ent] += val
                if amt is not None:
                    self._total_count[ent] += 1
                    self._total_sum[ent] += val
                if loc:
                    self._last_location[ent] = loc
            self._pending_records.clear()
            self._pending_ts = None

    def query_and_stage(
        self,
        entity_key: str,
        event_time: datetime,
        amount: float | None,
        location: str | None = None,
        fallback_avg_amount: float = 0.0,
    ) -> dict[str, float | str]:
        """Compute strictly-prior stats (< event_time) and stage current event for later commits."""
        now_utc = ensure_utc(event_time)
        self._flush_pending_before(now_utc)

        cutoff_24h = now_utc - timedelta(hours=24)
        cutoff_1h = now_utc - timedelta(hours=1)

        q24 = self._q24[entity_key]
        while q24 and q24[0][0] < cutoff_24h:
            _, old_val = q24.popleft()
            self._sum24[entity_key] -= old_val

        q1 = self._q1[entity_key]
        while q1 and q1[0][0] < cutoff_1h:
            _, old_val = q1.popleft()
            self._sum1[entity_key] -= old_val

        past_count = self._total_count[entity_key]
        past_avg = (
            self._total_sum[entity_key] / past_count
            if past_count > 0
            else float(fallback_avg_amount)
        )
        cur_amt = float(amount) if amount is not None else 0.0
        amt_ratio = cur_amt / past_avg if past_avg > 0.0 and amount is not None else 1.0

        stats: dict[str, float | str] = {
            "prior_count_total": float(past_count),
            "tx_count_1h": float(len(q1)),
            "spend_1h": round(max(0.0, self._sum1[entity_key]), 4),
            "tx_count_24h": float(len(q24)),
            "spend_24h": round(max(0.0, self._sum24[entity_key]), 4),
            "entity_past_avg_amt": round(past_avg, 4),
            "amt_to_avg_ratio": round(amt_ratio, 4),
            "last_location": self._last_location.get(entity_key, ""),
        }

        self._pending_ts = now_utc
        self._pending_records.append((entity_key, now_utc, amount, location))
        return stats
