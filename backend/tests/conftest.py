"""Pytest session bootstrap with ephemeral runtime secrets and test credentials."""

from __future__ import annotations

import os
import secrets

from backend.app.config import get_settings


def pytest_configure() -> None:
    """Inject fresh ephemeral secrets/test credentials if not provided in environment."""
    os.environ["SECRET_KEY"] = secrets.token_urlsafe(36)
    os.environ["ENTITY_HASH_SECRET"] = secrets.token_urlsafe(36)
    os.environ["SEED_DEMO_USERS"] = "true"
    os.environ["DEMO_ADMIN_USERNAME"] = "test_admin"
    os.environ["DEMO_ADMIN_PASSWORD"] = secrets.token_urlsafe(16)
    os.environ["DEMO_ANALYST_USERNAME"] = "test_analyst"
    os.environ["DEMO_ANALYST_PASSWORD"] = secrets.token_urlsafe(16)
    get_settings.cache_clear()
