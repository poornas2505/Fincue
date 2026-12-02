"""Sign-in needs a real password, and admin rights come only from ADMIN_EMAILS."""
import pytest

from tests.conftest import sign_up
from app.models import User
from app.security import hash_password, verify_password

EMAIL = "user@example.com"
PASSWORD = "correct horse battery"


@pytest.fixture()
def register(client, verification_emails):
    """Sign up and confirm the emailed link. Returns the response with the tokens."""
    def _register(client, email=EMAIL, password=PASSWORD, name="User"):
        return sign_up(client, verification_emails, email, password, name)
    return _register


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# --- password hashing ---

def test_hash_is_salted_and_verifies():
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first != second
    assert PASSWORD not in first
    assert verify_password(PASSWORD, first)
    assert not verify_password("wrong password", first)


def test_verify_rejects_missing_or_malformed_hash():
    assert not verify_password(PASSWORD, None)
    assert not verify_password(PASSWORD, "")
    assert not verify_password(PASSWORD, "not-a-hash")
    assert not verify_password(PASSWORD, "md5$1$1$1$AAAA$AAAA")


# --- C1: login ---

def test_login_without_password_is_rejected(client, db_session):
    """The old request shape (email and name only) must not return a token."""
    response = client.post("/auth/login", json={"email": EMAIL, "name": "Anyone"})
    assert response.status_code == 422
    assert db_session.query(User).count() == 0


def test_login_does_not_create_accounts(client, db_session):
    response = login(client, email="nobody@example.com")
    assert response.status_code == 401
    assert db_session.query(User).count() == 0


def test_register_then_login_and_use_token(client, db_session, register):
    registered = register(client)
    assert registered.status_code == 200
    me = client.get("/auth/me", headers=bearer(registered))
    assert me.status_code == 200
    assert me.json()["email"] == EMAIL

    user = db_session.query(User).filter(User.email == EMAIL).one()
    assert user.password_hash and PASSWORD not in user.password_hash

    logged_in = login(client)
    assert logged_in.status_code == 200
    assert client.get("/auth/me", headers=bearer(logged_in)).json()["email"] == EMAIL


def test_wrong_password_and_unknown_email_look_the_same(client, register):
    register(client)
    wrong = login(client, password="wrong password")
    unknown = login(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid email or password"}


def test_register_needs_a_password_of_at_least_8_characters(client, db_session, register):
    assert client.post("/auth/register", json={"email": EMAIL, "name": "User"}).status_code == 422
    assert register(client, password="short").status_code == 422
    assert db_session.query(User).count() == 0


def test_register_cannot_take_over_an_existing_email(client, register):
    register(client)
    again = register(client, password="another password")
    assert "access_token" not in again.json()
    assert login(client, password="another password").status_code == 401
    assert login(client).status_code == 200


def test_account_without_a_password_cannot_sign_in_by_email(client, db_session, register):
    """Accounts from before this change, and Google-only accounts, have no hash."""
    db_session.add(User(email="old@example.com", name="Old"))
    db_session.commit()
    assert login(client, email="old@example.com", password="").status_code in (401, 422)
    assert login(client, email="old@example.com", password="anything at all").status_code == 401
    # Registering over it must not set a password on it either.
    assert "access_token" not in register(client, email="old@example.com").json()
    assert db_session.query(User).one().password_hash is None
    assert login(client, email="old@example.com").status_code == 401


# --- C2: admin ---

def test_admin_at_beewise_is_not_an_admin_by_default(client, admin_emails, register):
    admin_emails("")
    token = register(client, email="admin@beewise.com")
    assert client.get("/admin/users", headers=bearer(token)).status_code == 403


def test_only_emails_in_admin_emails_are_admins(client, admin_emails, register):
    admin_emails("Boss@Example.com, second@example.com")
    boss = register(client, email="boss@example.com")
    other = register(client, email="other@example.com")
    builtin = register(client, email="admin@beewise.com")

    assert client.get("/admin/users", headers=bearer(boss)).status_code == 200
    assert client.get("/admin/users", headers=bearer(other)).status_code == 403
    assert client.get("/admin/users", headers=bearer(builtin)).status_code == 403


def test_admin_routes_need_a_token(client, admin_emails):
    admin_emails("boss@example.com")
    assert client.get("/admin/users").status_code == 401
