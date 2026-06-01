"""
Shared test fixtures and isolation helpers.

Used by all test modules to ensure clean environment,
database, config, and auth state between tests.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Generator

import pytest


@pytest.fixture(autouse=True)
def _clean_env() -> Generator[None, None, None]:
    """Reset well-known environment-scoped singletons before each test."""
    # Store original env values
    saved = dict(os.environ)

    yield

    # Restore original env
    os.environ.clear()
    os.environ.update(saved)

    # Reset config singleton
    from src.config import Config
    if hasattr(Config, '_instance'):
        Config._instance = None

    # Reset database singleton
    from src.storage import DatabaseManager
    if hasattr(DatabaseManager, '_instance'):
        DatabaseManager._instance = None

    # Reset auth module globals
    import src.auth as auth
    auth._auth_enabled = None
    auth._session_secret = None
    auth._password_hash_salt = None
    auth._password_hash_stored = None
    auth._rate_limit = {}

    # Reset search service singleton
    import src.search_service as svc
    svc._search_service = None


@pytest.fixture
def temp_data_dir() -> Generator[Path, None, None]:
    """Create a temporary data directory for tests that need file I/O."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def mock_env_auth_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable auth in the environment."""
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "dummy")