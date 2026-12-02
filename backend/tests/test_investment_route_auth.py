"""The investment worker and status routes are not open to the public (M1)."""
import pytest

from tests.test_auth_passwords import bearer, register  # noqa: F401  (register is a fixture)

ADMIN_ONLY = [
    ("get", "/investments/all-users-sync-status"),
    ("get", "/investments/live-worker-status"),
    ("post", "/investments/start-live-worker"),
    ("post", "/investments/stop-live-worker"),
]
SIGNED_IN = [("get", "/investments/background-sync-status")]


@pytest.mark.parametrize("method,path", ADMIN_ONLY + SIGNED_IN)
def test_anonymous_is_rejected(client, method, path):
    assert getattr(client, method)(path).status_code == 401


@pytest.mark.parametrize("method,path", ADMIN_ONLY)
def test_normal_user_cannot_use_admin_routes(client, admin_emails, register, method, path):
    admin_emails("boss@example.com")
    headers = bearer(register(client))
    assert getattr(client, method)(path, headers=headers).status_code == 403


def test_normal_user_can_read_background_status(client, register):
    headers = bearer(register(client))
    assert client.get("/investments/background-sync-status", headers=headers).status_code == 200


def test_admin_can_read_live_worker_status(client, admin_emails, register):
    admin_emails("boss@example.com")
    headers = bearer(register(client, email="boss@example.com"))
    response = client.get("/investments/live-worker-status", headers=headers)
    assert response.status_code == 200
    assert "is_running" in response.json()
