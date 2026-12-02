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


@pytest.fixture()
def db(db_session):
    """Short name for the test database session."""
    return db_session


@pytest.fixture()
def make_user(db_session):
    """Create and return a saved user."""
    import uuid

    from app.models import User

    def _make(email=None, name="Test User"):
        user = User(email=email or f"{uuid.uuid4().hex[:8]}@example.com", name=name)
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return _make


@pytest.fixture()
def client_as(db_session):
    """Return a function giving an API client already signed in as a given user."""
    from app.routers.auth import get_current_user

    def _client(user):
        app.dependency_overrides[get_db] = lambda: db_session
        app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app)

    try:
        yield _client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _isolated_rate_limiter(monkeypatch):
    """Give every test fresh in-process request counters and keep Redis out of it."""
    from app import rate_limit

    monkeypatch.setattr(rate_limit, "limiter", rate_limit.RateLimiter(redis_url=None))


@pytest.fixture(autouse=True)
def _cheap_password_hashing(monkeypatch):
    """The real scrypt cost takes a fraction of a second and 128 MB per hash.
    Tests use a small cost. Tests about the real cost set it back themselves."""
    from app import security

    monkeypatch.setattr(security, "_SCRYPT_N", 2 ** 10)
    monkeypatch.setattr(security, "_DUMMY_PASSWORD_HASH", security.hash_password("not a real password"))


@pytest.fixture(autouse=True)
def verification_emails(monkeypatch):
    """Catch sign-up verification emails instead of sending them.

    Returns the list of (address, link) pairs sent so far in this test. Its
    ``notices`` attribute lists the addresses told they already have an account.
    """
    from app.services.email_service import email_service

    class Sent(list):
        notices: list

    sent = Sent()
    sent.notices = []

    def record_notice(to_email, sign_in_url):
        sent.notices.append(to_email)
        return True

    def record(to_email, verify_url, valid_hours):
        sent.append((to_email, verify_url))
        return True

    monkeypatch.setattr(email_service, "enabled", True)
    monkeypatch.setattr(email_service, "send_verification_email", record)
    monkeypatch.setattr(email_service, "send_already_registered_email", record_notice)
    return sent


def link_token(link: str) -> str:
    """The token carried by a verification link."""
    from urllib.parse import unquote

    assert "/#verify=" in link
    return unquote(link.split("#verify=", 1)[1])


def sign_up(client, verification_emails, email, password, name="User"):
    """Sign up and confirm the emailed link, as a real user would.

    Returns the response that carries the tokens. When the sign-up is refused,
    or no link is sent because the address already has an account, returns the
    sign-up response instead.
    """
    before = len(verification_emails)
    started = client.post("/auth/register", json={"email": email, "password": password, "name": name})
    if started.status_code != 200:
        return started
    assert started.json() == {"verification_required": True, "email_sent": True}
    if len(verification_emails) == before:
        return started
    to_email, link = verification_emails[-1]
    assert to_email == email.lower()
    return client.post("/auth/verify-email", json={"token": link_token(link), "password": password})
