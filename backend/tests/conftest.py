"""Shared fixtures for backend tests.

The tests need a real Postgres database because the models use
Postgres-only column types. Point TEST_DATABASE_URL at a throwaway
database whose name contains "test"; every table in it is dropped and
recreated at the start of the run. Without TEST_DATABASE_URL the tests
are skipped (or fail when running in CI).
"""
import os

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

# Settings are read when app.config is first imported, so set them here,
# before any test module imports the app.
os.environ.setdefault("PLAID_CLIENT_ID", "test-placeholder")
os.environ.setdefault("PLAID_SECRET", "test-placeholder")
os.environ.setdefault("ENCRYPTION_KEY", "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=")
os.environ.setdefault("JWT_SECRET", "test-placeholder")
if TEST_DATABASE_URL:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL


def _require_test_database() -> None:
    if not TEST_DATABASE_URL:
        message = "TEST_DATABASE_URL is not set"
        if os.environ.get("CI"):
            pytest.fail(message)
        pytest.skip(message)
    database_name = TEST_DATABASE_URL.rsplit("/", 1)[-1].split("?", 1)[0]
    if "test" not in database_name:
        pytest.fail(
            "Refusing to run: the TEST_DATABASE_URL database name must contain "
            "'test' because all of its tables are dropped."
        )


@pytest.fixture(scope="session")
def engine():
    _require_test_database()
    from app.database import Base, engine
    import app.models  # noqa: F401  (registers every table on Base)

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db(engine):
    from app.database import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def client(engine):
    from fastapi.testclient import TestClient
    from app.main import app

    # Not used as a context manager, so startup hooks (background jobs)
    # do not run.
    return TestClient(app)
