from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.security import rate_limiter


def _build_test_client(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(settings, "llm_provider", "rules")
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "require_auth", True)
    monkeypatch.setattr(settings, "api_auth_token", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1000)
    rate_limiter.reset()

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)

    def override():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    return engine, override


@pytest.fixture
def raw_client(tmp_path: Path, monkeypatch):
    engine, override = _build_test_client(tmp_path, monkeypatch)
    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)


@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    engine, override = _build_test_client(tmp_path, monkeypatch)
    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        reg = c.post(
            "/api/auth/register",
            json={"name": "Test Student", "email": "student@example.edu", "password": "StrongPassword123!"},
        )
        assert reg.status_code == 200, reg.text
        c.headers["Authorization"] = f"Bearer {reg.json()['token']}"
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
