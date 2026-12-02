"""Shared test setup.

Unit tests need no services. Tests marked with the `db` fixture need a
Postgres database and are skipped unless TEST_DATABASE_URL is set, for example:

    TEST_DATABASE_URL=postgresql://localhost/beewise_test python -m pytest tests
"""
import os

# Placeholder settings so `app` can be imported. Set before any app import.
os.environ.setdefault("PLAID_CLIENT_ID", "test-placeholder")
os.environ.setdefault("PLAID_SECRET", "test-placeholder")
os.environ.setdefault("ENCRYPTION_KEY", "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=")
os.environ.setdefault("JWT_SECRET", "test-placeholder-secret-of-enough-length-000")
if os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

import uuid

import pytest


@pytest.fixture
def db():
    """A session on the test database with a fresh schema."""
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not set")
    from app.database import Base, SessionLocal, engine
    import app.models  # noqa: F401  (registers the tables)

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


@pytest.fixture
def make_user(db):
    """Create and return a saved user."""
    from app.models import User

    def _make(email=None, name="Test User"):
        user = User(email=email or f"{uuid.uuid4().hex[:8]}@example.com", name=name)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    return _make


@pytest.fixture
def client_as(db):
    """Return a function giving an API client signed in as a given user."""
    from fastapi.testclient import TestClient

    from app.database import get_db
    from app.main import app
    from app.routers.auth import get_current_user

    def _client(user):
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app)

    yield _client
    app.dependency_overrides.clear()
