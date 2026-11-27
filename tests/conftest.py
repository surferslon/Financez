import pytest

import settings
from infra import db


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Every test gets its own empty database and no client."""
    path = tmp_path / "test.sqlite3"
    monkeypatch.setattr(settings, "DATABASE_PATH", str(path))
    monkeypatch.setattr(settings, "LOG_PATH", str(tmp_path / "test.log"))
    monkeypatch.setattr(settings, "CLIENT_URL", "")
    monkeypatch.setattr(settings, "CLIENT_SYNC_TOKEN", "")
    db.configure(path)
    return path
