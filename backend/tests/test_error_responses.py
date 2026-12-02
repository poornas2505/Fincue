"""L2: unexpected errors are logged, and the client only gets a fixed message."""
import logging
import uuid

from fastapi.testclient import TestClient

from app.errors import log_error_reference

SECRET_DETAIL = "FATAL: password authentication failed for user beewise; request_id=abc123"


def test_reference_is_logged_with_the_real_error(caplog):
    logger = logging.getLogger("test.errors")
    with caplog.at_level(logging.ERROR):
        reference = log_error_reference(logger, "Something failed", RuntimeError(SECRET_DETAIL))
    assert len(reference) == 12
    assert reference in caplog.text
    assert SECRET_DETAIL in caplog.text


def test_link_token_failure_does_not_return_exception_text(monkeypatch, caplog):
    from app.database import get_db
    from app.main import app
    from app.models import User
    from app.plaid_client import plaid_client
    from app.routers.auth import get_current_user

    def boom(**kwargs):
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(plaid_client, "create_link_token", boom)
    user = User(id=uuid.uuid4(), email="a@example.com", name="A", tier="Basic")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: None
    try:
        with caplog.at_level(logging.ERROR):
            response = TestClient(app).post("/link/token", json={})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail.startswith("Could not create link token. Reference: ")
    assert "password" not in response.text and "abc123" not in response.text
    # The real error is still in the server log, findable by the reference.
    reference = detail.rsplit(" ", 1)[-1]
    assert reference in caplog.text and SECRET_DETAIL in caplog.text


def test_cleanup_failure_is_an_error_status_without_details(db, make_user, client_as, monkeypatch):
    user = make_user()

    def boom():
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(db, "commit", boom)
    response = client_as(user).post("/cleanup")
    # Before the fix this was HTTP 200 with the exception text in the body.
    assert response.status_code == 500
    assert response.json()["detail"].startswith("Failed to clean up. Reference: ")
    assert "password" not in response.text


def test_cleanup_still_works(make_user, client_as):
    response = client_as(make_user()).post("/cleanup")
    assert response.status_code == 200
    assert "error" not in response.json()
