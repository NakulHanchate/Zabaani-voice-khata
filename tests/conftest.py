"""Shared pytest fixtures providing an isolated SQLite database and keyless environment."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Yield a FastAPI TestClient backed by a fresh temp SQLite DB with no API key."""
    db_file = tmp_path / "test_zabaani.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("ZABAANI_DISABLE_DOTENV", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with TestClient(app) as test_client:
        yield test_client
