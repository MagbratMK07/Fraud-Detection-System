"""Simulated live-feed replay endpoints reading holdout domain samples through ScoringService."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import PROJECT_ROOT
from backend.app.database import get_db
from backend.app.models import FraudEvent, User
from backend.app.schemas import FraudEventOut, LiveFeedTickRequest, LiveFeedTickResponse
from backend.app.security import require_roles
from backend.app.services.audit import ensure_visible_domain, scoring_service
from backend.app.services.csv_utils import clean_row_dict, read_csv_preserving_ids
from backend.app.services.scoring import ModelNotTrainedError
from ml.domains import domain_registry

router = APIRouter(prefix="/api/v1/live-feed", tags=["live_feed"])


@lru_cache(maxsize=8)
def _load_replay_dataframe(fraud_domain: str) -> pd.DataFrame:
    sample_path = PROJECT_ROOT / "ml" / "artifacts" / fraud_domain / "replay_sample.csv"
    if not sample_path.exists():
        raise FileNotFoundError(f"Replay sample not found at '{sample_path}'.")
    return read_csv_preserving_ids(sample_path)


@router.get("/replay-info")
def get_replay_info(
    _user: User = Depends(require_roles("admin", "analyst")),
) -> dict[str, Any]:
    """Return replay sample sizes and maturity status for visible domains."""
    domains_info: list[dict[str, Any]] = []
    for meta in domain_registry.list_metadata(include_hidden=False):
        sample_path = PROJECT_ROOT / "ml" / "artifacts" / meta.domain_id / "replay_sample.csv"
        total_rows = 0
        if sample_path.exists():
            total_rows = len(_load_replay_dataframe(meta.domain_id))
        domains_info.append(
            {
                "fraud_domain": meta.domain_id,
                "display_name": meta.display_name,
                "maturity": meta.maturity,
                "scoring_mode": meta.scoring_mode,
                "replay_available": sample_path.exists() and total_rows > 0,
                "total_rows": total_rows,
            }
        )
    return {"domains": domains_info}


@router.post("/tick", response_model=LiveFeedTickResponse, status_code=status.HTTP_201_CREATED)
def replay_live_feed_tick(
    req: LiveFeedTickRequest,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin", "analyst")),
) -> LiveFeedTickResponse:
    """Replay the next slice of holdout test events through the live ScoringService."""
    ensure_visible_domain(req.fraud_domain)
    try:
        df = _load_replay_dataframe(req.fraud_domain)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    total_rows = len(df)
    if total_rows == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Replay sample for domain '{req.fraud_domain}' is empty.",
        )

    start = req.offset % total_rows
    end = start + req.batch_size
    wrapped = end >= total_rows
    if end <= total_rows:
        slice_df = df.iloc[start:end]
    else:
        rem = end - total_rows
        slice_df = pd.concat([df.iloc[start:], df.iloc[:rem]], axis=0)
    next_offset = end % total_rows

    scored: list[FraudEvent] = []
    for raw_row in slice_df.to_dict(orient="records"):
        cleaned = clean_row_dict(raw_row)
        try:
            evt = scoring_service.score_event(
                db=db,
                fraud_domain=req.fraud_domain,
                raw_payload=cleaned,
                source="live_feed",
                commit=False,
            )
            scored.append(evt)
        except ModelNotTrainedError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
        except ValueError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Replay row validation error: {exc}",
            ) from exc

    db.commit()
    for evt in scored:
        db.refresh(evt)

    return LiveFeedTickResponse(
        fraud_domain=req.fraud_domain,
        events=[FraudEventOut.model_validate(e) for e in scored],
        next_offset=next_offset,
        total_available=total_rows,
        wrapped=wrapped,
    )
