"""Shared test setup: an in-memory SQLite database and an API client that uses it."""
import os

# Placeholders so app.config loads without a .env file. Nothing here is a real secret.
os.environ.setdefault("PLAID_CLIENT_ID", "test-placeholder")
os.environ.setdefault("PLAID_SECRET", "test-placeholder")
os.environ.setdefault("ENCRYPTION_KEY", "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=")
os.environ.setdefault("JWT_SECRET", "placeholder-placeholder-placeholder")  # not a secret. gitleaks:allow

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):
    """SQLite has no JSONB. Plain JSON is enough for tests."""
    return "JSON"


@compiles(UUID, "sqlite")
def _uuid_on_sqlite(element, compiler, **kw):
    """SQLite has no UUID type. SQLAlchemy stores the 32 hex characters."""
    return "CHAR(32)"


@compiles(BigInteger, "sqlite")
def _bigint_on_sqlite(element, compiler, **kw):
    """SQLite only auto-numbers a primary key declared as INTEGER."""
    return "INTEGER"


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def admin_emails(monkeypatch):
    """Set ADMIN_EMAILS for one test: admin_emails("a@example.com,b@example.com")."""
    def _set(value: str):
        monkeypatch.setattr(settings, "admin_emails", value)
    _set("")
    return _set


@pytest.fixture(autouse=True)
def _isolated_rate_limiter(monkeypatch):
    """Give every test fresh in-process request counters and keep Redis out of it."""
    from app import rate_limit

    monkeypatch.setattr(rate_limit, "limiter", rate_limit.RateLimiter(redis_url=None))
