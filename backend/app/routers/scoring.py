"""Unified manual scoring and CSV batch upload/download routes."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import FraudEvent, UploadBatch, User
from backend.app.schemas import (
    FraudEventOut,
    ManualScoreRequest,
    UploadBatchOut,
    UploadBatchResponse,
)
from backend.app.security import require_roles
from backend.app.services.audit import (
    ensure_visible_domain,
    record_audit_log,
    scoring_service,
)
from backend.app.services.csv_utils import (
    MAX_CSV_UPLOAD_BYTES,
    MAX_CSV_UPLOAD_ROWS,
    apply_column_mapping,
    clean_row_dict,
    read_csv_preserving_ids,
    stream_events_csv,
    validate_csv_columns,
)
from backend.app.services.scoring import ModelNotTrainedError
from ml.features_common import parse_event_datetime

router = APIRouter(prefix="/api/v1/score", tags=["scoring"])


def _parse_column_mapping(raw_mapping: str | None) -> dict[str, str]:
    if not raw_mapping or not raw_mapping.strip():
        return {}
    try:
        parsed = json.loads(raw_mapping)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid JSON in column_mapping: {exc}",
        ) from exc
    if not isinstance(parsed, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="column_mapping must be a JSON object mapping field names to CSV column names.",
        )
    return {k.strip(): v.strip() for k, v in parsed.items()}


def _sort_key_for_csv_row(
    row_idx: int,
    cleaned_row: dict[str, Any],
) -> tuple[int, str, int]:
    ts_val = (
        cleaned_row.get("trans_date_trans_time")
        or cleaned_row.get("event_time")
        or cleaned_row.get("timestamp")
    )
    if ts_val is not None and str(ts_val).strip() != "":
        try:
            dt = parse_event_datetime(ts_val)
            return (0, dt.isoformat(), row_idx)
        except ValueError:
            pass
    step_val = cleaned_row.get("step")
    if step_val is not None and str(step_val).strip() != "":
        try:
            return (0, f"{float(step_val):015.4f}", row_idx)
        except ValueError:
            pass
    return (1, "", row_idx)


@router.post("/manual", response_model=FraudEventOut, status_code=status.HTTP_201_CREATED)
def score_manual_transaction(
    req: ManualScoreRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "analyst")),
) -> FraudEvent:
    """Validate and score a single transaction/login event through the unified scoring service."""
    ensure_visible_domain(req.fraud_domain)
    try:
        event = scoring_service.score_event(
            db=db,
            fraud_domain=req.fraud_domain,
            raw_payload=req.payload,
            source="manual",
            commit=False,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except ModelNotTrainedError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    record_audit_log(
        db=db,
        actor_user=current_user,
        action="score.manual",
        target_type="fraud_event",
        target_id=str(event.id),
        fraud_domain=req.fraud_domain,
        details={"risk_level": event.risk_level, "fraud_probability": event.fraud_probability},
    )
    db.commit()
    db.refresh(event)
    return event


@router.post("/upload", response_model=UploadBatchResponse, status_code=status.HTTP_201_CREATED)
async def upload_and_score_csv(
    fraud_domain: str = Form("card"),
    column_mapping: str | None = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "analyst")),
) -> UploadBatchResponse:
    """Validate CSV columns & rows, score valid rows sequentially without leakage, and return batch report."""
    ensure_visible_domain(fraud_domain)
    mapping = _parse_column_mapping(column_mapping)

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded CSV file is empty.")
    if len(raw_bytes) > MAX_CSV_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"CSV exceeds maximum allowed size of {MAX_CSV_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )

    try:
        df = read_csv_preserving_ids(raw_bytes)
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unable to parse CSV file: {exc}",
        ) from exc

    if df.empty:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSV contains headers only (0 data rows).")
    if len(df) > MAX_CSV_UPLOAD_ROWS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"CSV contains {len(df)} rows; maximum supported per upload is {MAX_CSV_UPLOAD_ROWS}.",
        )

    try:
        mapped_df = apply_column_mapping(df, mapping)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": str(exc), "found_columns": [str(c) for c in df.columns]},
        ) from exc

    missing_errors = validate_csv_columns(fraud_domain, [str(c) for c in mapped_df.columns])
    if missing_errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Uploaded CSV is missing required columns.",
                "missing_columns": missing_errors,
                "found_columns": [str(c) for c in df.columns],
            },
        )

    batch = UploadBatch(
        fraud_domain=fraud_domain,
        filename=file.filename or "upload.csv",
        uploaded_by_user_id=current_user.id,
        column_mapping_json=mapping,
        total_rows=int(len(mapped_df)),
    )
    db.add(batch)
    db.flush()

    prepared_rows = [
        (idx + 1, clean_row_dict(record))
        for idx, record in enumerate(mapped_df.to_dict(orient="records"))
    ]
    # Score chronologically so strict-prior velocity features remain accurate within multi-row uploads
    prepared_rows.sort(key=lambda pair: _sort_key_for_csv_row(pair[0], pair[1]))

    row_errors: list[dict[str, Any]] = []
    scored_events: list[FraudEvent] = []
    risk_counts: Counter[str] = Counter()

    for orig_row_num, row_payload in prepared_rows:
        try:
            evt = scoring_service.score_event(
                db=db,
                fraud_domain=fraud_domain,
                raw_payload=row_payload,
                source="csv_upload",
                batch_id=batch.id,
                commit=False,
            )
            scored_events.append(evt)
            risk_counts[evt.risk_level] += 1
        except ModelNotTrainedError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
        except (ValueError, KeyError, TypeError) as exc:
            row_errors.append({"row": orig_row_num, "error": str(exc)})

    row_errors.sort(key=lambda item: item["row"])
    avg_prob = (
        round(sum(e.fraud_probability for e in scored_events) / len(scored_events), 4)
        if scored_events
        else 0.0
    )

    batch.processed_rows = len(scored_events)
    batch.error_rows = len(row_errors)
    batch.errors_json = row_errors
    batch.summary_json = {
        "Legitimate": int(risk_counts.get("Legitimate", 0)),
        "Review": int(risk_counts.get("Review", 0)),
        "Block": int(risk_counts.get("Block", 0)),
        "avg_fraud_probability": avg_prob,
    }

    record_audit_log(
        db=db,
        actor_user=current_user,
        action="score.csv_upload",
        target_type="upload_batch",
        target_id=str(batch.id),
        fraud_domain=fraud_domain,
        details={
            "filename": batch.filename,
            "total_rows": batch.total_rows,
            "processed_rows": batch.processed_rows,
            "error_rows": batch.error_rows,
        },
    )
    db.commit()
    db.refresh(batch)

    return UploadBatchResponse(
        batch=UploadBatchOut.model_validate(batch),
        download_url=f"/api/v1/score/batches/{batch.id}/download",
        events_preview=[FraudEventOut.model_validate(e) for e in scored_events[:25]],
    )


@router.get("/batches", response_model=list[UploadBatchOut])
def list_upload_batches(
    fraud_domain: str | None = None,
    limit: int = 25,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> list[UploadBatch]:
    """List recent CSV upload batches with summary metrics and error counts."""
    query = db.query(UploadBatch)
    if fraud_domain:
        ensure_visible_domain(fraud_domain)
        query = query.filter(UploadBatch.fraud_domain == fraud_domain)
    return query.order_by(UploadBatch.created_at.desc(), UploadBatch.id.desc()).limit(min(limit, 100)).all()


@router.get("/batches/{batch_id}", response_model=UploadBatchResponse)
def get_upload_batch(
    batch_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> UploadBatchResponse:
    """Return batch metadata, row validation errors, and preview scored events."""
    batch = db.query(UploadBatch).filter(UploadBatch.id == batch_id).first()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload batch not found.")
    events = (
        db.query(FraudEvent)
        .filter(FraudEvent.batch_id == batch_id)
        .order_by(FraudEvent.id.asc())
        .limit(100)
        .all()
    )
    return UploadBatchResponse(
        batch=UploadBatchOut.model_validate(batch),
        download_url=f"/api/v1/score/batches/{batch.id}/download",
        events_preview=[FraudEventOut.model_validate(e) for e in events],
    )


@router.get("/batches/{batch_id}/download")
def download_upload_batch_csv(
    batch_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
):
    """Download formula-safe scored CSV results with masked identifiers for an upload batch."""
    batch = db.query(UploadBatch).filter(UploadBatch.id == batch_id).first()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload batch not found.")

    events = (
        db.query(FraudEvent)
        .filter(FraudEvent.batch_id == batch_id)
        .order_by(FraudEvent.id.asc())
        .all()
    )
    return stream_events_csv(events, filename=f"fraudshield_{batch.fraud_domain}_batch_{batch.id}.csv")
