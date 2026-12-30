"""Shared CSV column validation, mapping, formula-safe export, and replay helpers."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi.responses import StreamingResponse

from backend.app.models import FraudEvent

MAX_CSV_UPLOAD_ROWS = 10_000
MAX_CSV_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB

STRING_ID_COLUMNS = {
    "cc_num",
    "card_number",
    "entity_id",
    "origin_account",
    "nameOrig",
    "dest_account",
    "nameDest",
    "user_id",
    "username",
    "email",
    "trans_num",
    "transaction_id",
    "external_event_id",
}


def read_csv_preserving_ids(source: Path | bytes | str) -> pd.DataFrame:
    """Read CSV bytes or file path while preserving long numeric identifiers as strings."""
    if isinstance(source, (bytes, bytearray)):
        header_buf = io.BytesIO(source)
        data_buf = io.BytesIO(source)
    else:
        header_buf = source
        data_buf = source

    header_cols = pd.read_csv(header_buf, nrows=0).columns
    dtype_map = {col: str for col in header_cols if str(col).strip() in STRING_ID_COLUMNS}
    return pd.read_csv(data_buf, dtype=dtype_map)


def clean_row_dict(raw_row: dict[Any, Any]) -> dict[str, Any]:
    """Convert numpy scalars and NaN/NaT values into native Python JSON-safe values."""
    cleaned: dict[str, Any] = {}
    for key, value in raw_row.items():
        clean_key = str(key).strip()
        if value is None or pd.isna(value):
            cleaned[clean_key] = None
        elif hasattr(value, "item"):
            cleaned[clean_key] = value.item()
        else:
            cleaned[clean_key] = value
    return cleaned

# Each tuple is a required field group (at least one alias column must be present).
DOMAIN_REQUIRED_COLUMN_GROUPS: dict[str, list[tuple[str, ...]]] = {
    "card": [
        ("cc_num", "entity_id", "card_number"),
        ("trans_date_trans_time", "event_time"),
        ("amt", "amount"),
        ("category",),
    ],
    "bank_transfer": [
        ("origin_account", "nameOrig", "entity_id"),
        ("event_time", "step"),
        ("amount", "amt"),
        ("transfer_type", "type", "channel", "payment_mode"),
    ],
    "account_takeover": [
        ("user_id", "username", "email", "entity_id"),
        ("timestamp", "event_time"),
    ],
}


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection payloads on exported string cells."""
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def apply_column_mapping(
    df: pd.DataFrame,
    column_mapping: dict[str, str] | None,
) -> pd.DataFrame:
    """Map user-provided CSV column names onto canonical domain field names."""
    if not column_mapping:
        return df

    mapped = df.copy()
    missing_sources: list[str] = []
    for canonical_name, csv_col in column_mapping.items():
        if not csv_col:
            continue
        if csv_col not in mapped.columns:
            missing_sources.append(f"{canonical_name} <- '{csv_col}'")
            continue
        if canonical_name != csv_col:
            mapped[canonical_name] = mapped[csv_col]

    if missing_sources:
        raise ValueError(
            "Mapped CSV column(s) not found in uploaded header: " + ", ".join(missing_sources)
        )
    return mapped


def validate_csv_columns(fraud_domain: str, columns: list[str]) -> list[str]:
    """Check whether required domain column groups exist in uploaded CSV headers."""
    col_set = {str(c).strip() for c in columns}
    required_groups = DOMAIN_REQUIRED_COLUMN_GROUPS.get(fraud_domain, [])
    errors: list[str] = []
    for aliases in required_groups:
        if not any(alias in col_set for alias in aliases):
            errors.append(f"Missing required column (accepted: {', '.join(aliases)})")
    return errors


def _format_reasons_summary(reasons: list[dict[str, Any]]) -> str:
    return " | ".join(
        str(item.get("detail") or item.get("label") or item.get("feature", ""))
        for item in reasons[:3]
    )


def stream_events_csv(events: list[FraudEvent], filename: str) -> StreamingResponse:
    """Generate a formula-safe downloadable CSV containing masked identifiers and scores."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "id",
            "fraud_domain",
            "source",
            "event_time",
            "entity_masked",
            "amount",
            "currency",
            "channel",
            "location",
            "ml_probability",
            "rule_score",
            "fraud_probability",
            "risk_level",
            "top_reasons",
            "model_version",
            "analyst_status",
            "analyst_notes",
        ]
    )

    for evt in events:
        writer.writerow(
            [
                evt.id,
                sanitize_csv_cell(evt.fraud_domain),
                sanitize_csv_cell(evt.source),
                evt.event_time.isoformat() if evt.event_time else "",
                sanitize_csv_cell(evt.entity_masked),
                evt.amount if evt.amount is not None else "",
                sanitize_csv_cell(evt.currency or ""),
                sanitize_csv_cell(evt.channel or ""),
                sanitize_csv_cell(evt.location or ""),
                evt.ml_probability,
                evt.rule_score,
                evt.fraud_probability,
                sanitize_csv_cell(evt.risk_level),
                sanitize_csv_cell(_format_reasons_summary(evt.top_reasons_json or [])),
                sanitize_csv_cell(evt.model_version),
                sanitize_csv_cell(evt.analyst_status),
                sanitize_csv_cell(evt.analyst_notes or ""),
            ]
        )

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
