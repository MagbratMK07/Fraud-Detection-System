"""Core FastAPI application factory and foundational health/domain endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import get_settings
from backend.app.database import SessionLocal, engine, get_db, init_db
from backend.app.models import SystemSetting
from backend.app.routers import admin, analytics, auth, events, live_feed, scoring
from backend.app.seed import seed_database
from backend.app.services.rate_limit import LoginRateLimiter
from ml.domains import domain_registry


def create_app(
    engine_override: Engine | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> FastAPI:
    """Create and configure the FraudShield FastAPI application."""
    settings = get_settings()
    active_engine = engine_override or engine
    active_session_factory = session_factory or SessionLocal

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        """Initialize database schema and idempotent seed data on startup."""
        init_db(active_engine)
        with active_session_factory() as db:
            seed_database(db)
        yield

    app = FastAPI(
        title=f"{settings.app_name} Multi-Domain Fraud Detection API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.login_limiter = LoginRateLimiter(
        max_failures=settings.login_rate_limit_max_failures,
        window_seconds=settings.login_rate_limit_window_seconds,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/v1/health", tags=["health"])
    def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
        db.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "app_name": settings.app_name,
            "environment": settings.environment,
            "simulated_data_mode": settings.simulated_data_mode,
            "registered_domains": domain_registry.list_ids(),
        }

    @app.get("/api/v1/domains", tags=["domains"])
    def list_domains(db: Session = Depends(get_db)) -> dict[str, Any]:
        settings_by_domain = {
            row.fraud_domain: row for row in db.query(SystemSetting).all()
        }
        domains_payload: list[dict[str, Any]] = []
        for meta in domain_registry.list_metadata():
            item = asdict(meta)
            setting = settings_by_domain.get(meta.domain_id)
            item["review_threshold"] = (
                setting.review_threshold if setting else meta.default_review_threshold
            )
            item["block_threshold"] = (
                setting.block_threshold if setting else meta.default_block_threshold
            )
            item["rule_weight"] = (
                setting.rule_weight
                if setting
                else (1.0 if meta.scoring_mode == "rules_only" else 0.0)
            )
            item["active_model_version"] = (
                setting.active_model_version if setting else None
            )
            domains_payload.append(item)

        return {"domains": domains_payload}

    for router in (
        auth.router,
        scoring.router,
        live_feed.router,
        events.router,
        analytics.router,
        admin.router,
    ):
        app.include_router(router)

    return app


app = create_app()
