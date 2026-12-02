"""Per-email sign-in throttle, the scrypt cost upgrade, changing a password,
and the limits on routes that call paid or slow services."""
import pytest

from app import rate_limit, security
from app.models import RefreshToken, User
from app.routers import auth
from app.security import (
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)

EMAIL = "user@example.com"
PASSWORD = "correct horse battery"
NEW_PASSWORD = "a different long password"


@pytest.fixture()
def user(db_session):
    user = User(email=EMAIL, name="User", password_hash=hash_password(PASSWORD))
    db_session.add(user)
    db_session.commit()
    return user


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def change_password(client, tokens, current=PASSWORD, new=NEW_PASSWORD):
    return client.post(
        "/auth/password",
        json={"current_password": current, "new_password": new},
        headers=bearer(tokens),
    )


@pytest.fixture()
def no_address_limit(monkeypatch):
    """Take the per-address allowance out of the way, as if every request came
    from a different address. Limits by user and by email stay on."""
    real_hit = rate_limit.limiter.hit
    calls = iter(range(10 ** 6))

    def hit(key, window_seconds):
        if key.startswith("ratelimit:auth:"):
            key = f"{key}:{next(calls)}"
        return real_hit(key, window_seconds)

    monkeypatch.setattr(rate_limit.limiter, "hit", hit)


# --- per-email sign-in throttle ---

def test_guessing_one_email_from_many_addresses_is_cut_off(client, user, no_address_limit):
    codes = [login(client, password=f"wrong-guess-{n}").status_code for n in range(12)]
    assert codes == [401] * auth.LOGIN_ATTEMPTS_PER_EMAIL + [429, 429]
    # The right password is refused too until the window ends.
    blocked = login(client)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_email_throttle_ignores_letter_case_and_other_emails(client, user, db_session, no_address_limit):
    db_session.add(User(email="other@example.com", name="Other", password_hash=hash_password(PASSWORD)))
    db_session.commit()
    for n in range(auth.LOGIN_ATTEMPTS_PER_EMAIL):
        email = EMAIL.upper() if n % 2 else EMAIL
        assert login(client, email=email, password="wrong").status_code == 401
    assert login(client, email="USER@example.com").status_code == 429
    # Someone else's sign-in is not affected.
    assert login(client, email="other@example.com").status_code == 200


def test_unknown_email_is_throttled_the_same_way(client, no_address_limit):
    codes = [login(client, email="nobody@example.com").status_code for _ in range(11)]
    assert codes == [401] * auth.LOGIN_ATTEMPTS_PER_EMAIL + [429]


def test_normal_sign_ins_stay_under_the_email_throttle(client, user, no_address_limit):
    assert all(login(client).status_code == 200 for _ in range(auth.LOGIN_ATTEMPTS_PER_EMAIL))


def test_email_throttle_is_off_when_rate_limiting_is_disabled(client, user, monkeypatch):
    monkeypatch.setattr(rate_limit.settings, "rate_limit_enabled", False)
    assert all(login(client, password="wrong").status_code == 401 for _ in range(15))
    assert login(client).status_code == 200


# --- scrypt cost ---

def test_production_cost_is_at_least_2_to_the_17(monkeypatch):
    monkeypatch.undo()  # drop the cheap test cost
    assert security._SCRYPT_N >= 2 ** 17
    stored = hash_password(PASSWORD)
    assert stored.split("$")[1] == str(security._SCRYPT_N)
    assert verify_password(PASSWORD, stored)
    assert not verify_password("wrong password", stored)
    assert not password_needs_rehash(stored)


def test_hash_made_with_the_old_cost_still_verifies_and_is_flagged(monkeypatch):
    monkeypatch.setattr(security, "_SCRYPT_N", 2 ** 9)
    old = hash_password(PASSWORD)
    monkeypatch.setattr(security, "_SCRYPT_N", 2 ** 10)
    assert verify_password(PASSWORD, old)
    assert password_needs_rehash(old)
    assert not password_needs_rehash(hash_password(PASSWORD))
    assert not password_needs_rehash(None)
    assert not password_needs_rehash("not-a-hash")


def test_absurd_stored_cost_is_refused_not_run():
    stored = hash_password(PASSWORD).split("$")
    stored[1] = str(2 ** 30)
    assert not verify_password(PASSWORD, "$".join(stored))


def test_sign_in_upgrades_an_old_hash(client, db_session, monkeypatch):
    monkeypatch.setattr(security, "_SCRYPT_N", 2 ** 9)
    old = hash_password(PASSWORD)
    monkeypatch.setattr(security, "_SCRYPT_N", 2 ** 10)
    db_session.add(User(email=EMAIL, name="User", password_hash=old))
    db_session.commit()

    # A wrong password leaves the hash alone.
    assert login(client, password="wrong").status_code == 401
    assert db_session.query(User).one().password_hash == old

    assert login(client).status_code == 200
    db_session.expire_all()
    upgraded = db_session.query(User).one().password_hash
    assert upgraded != old and upgraded.split("$")[1] == str(2 ** 10)
    assert login(client).status_code == 200
    assert db_session.query(User).one().password_hash == upgraded


# --- changing a password ---

def test_change_password_needs_a_token(client):
    response = client.post("/auth/password", json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert response.status_code == 401


def test_change_password_with_the_wrong_current_password(client, user):
    tokens = login(client).json()
    response = change_password(client, tokens, current="not the password")
    assert response.status_code == 400
    assert response.json() == {"detail": "Current password is incorrect"}
    # Nothing changed, and the session is still good.
    assert client.get("/auth/me", headers=bearer(tokens)).status_code == 200
    assert login(client).status_code == 200


def test_change_password_rejects_weak_or_unchanged_passwords(client, user):
    tokens = login(client).json()
    assert change_password(client, tokens, new="short").status_code == 422
    assert change_password(client, tokens, new=PASSWORD).status_code == 400
    assert login(client).status_code == 200


def test_change_password_signs_out_every_other_session(client, user, db_session):
    this_device = login(client).json()
    other_device = login(client).json()

    response = change_password(client, this_device)
    assert response.status_code == 200
    fresh = response.json()
    assert fresh["access_token"] and fresh["refresh_token"]

    # Old access and refresh tokens are dead on both devices.
    assert client.get("/auth/me", headers=bearer(this_device)).status_code == 401
    assert client.get("/auth/me", headers=bearer(other_device)).status_code == 401
    for old in (this_device, other_device):
        refreshed = client.post("/auth/refresh", json={"refresh_token": old["refresh_token"]})
        assert refreshed.status_code == 401

    # The caller carries on with the new pair.
    me = client.get("/auth/me", headers=bearer(fresh))
    assert me.status_code == 200 and me.json()["has_password"] is True
    assert client.post("/auth/refresh", json={"refresh_token": fresh["refresh_token"]}).status_code == 200
    assert db_session.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).count() == 1

    # Only the new password signs in.
    assert login(client).status_code == 401
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_google_only_account_cannot_add_a_password_with_a_token(client, db_session):
    google_user = User(email="g@example.com", name="G", google_id="google-sub-1")
    db_session.add(google_user)
    db_session.commit()
    tokens = {"access_token": create_access_token(google_user.id)}

    assert client.get("/auth/me", headers=bearer(tokens)).json()["has_password"] is False
    response = change_password(client, tokens, current="anything at all")
    assert response.status_code == 400
    db_session.expire_all()
    assert db_session.query(User).one().password_hash is None


def test_current_password_guessing_with_a_stolen_token_is_cut_off(client, user):
    tokens = login(client).json()
    codes = [change_password(client, tokens, current=f"guess-{n}").status_code for n in range(7)]
    assert codes == [400, 400, 400, 400, 400, 429, 429]
    assert change_password(client, tokens).status_code == 429
    assert login(client).status_code == 200


# --- limits on routes that call paid or slow services ---

@pytest.fixture()
def signed_in(user):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _statuses(call, times):
    return [call().status_code for _ in range(times)]


def test_zipcode_lookup_is_limited_per_user(client, signed_in, monkeypatch, db_session):
    lookups = []

    def fake_lookup(zipcode):
        lookups.append(zipcode)
        return {"city": "Springfield", "state": "IL"}

    monkeypatch.setattr(auth.location_service, "lookup_city_state_from_zipcode", fake_lookup)
    codes = _statuses(lambda: client.get("/auth/location/zipcode/62704", headers=signed_in), 22)
    assert codes == [200] * 20 + [429, 429]
    assert len(lookups) == 20

    # Another user has their own allowance.
    other = User(email="other@example.com", name="Other")
    db_session.add(other)
    db_session.commit()
    other_headers = {"Authorization": f"Bearer {create_access_token(other.id)}"}
    assert client.get("/auth/location/zipcode/62704", headers=other_headers).status_code == 200


def test_invitations_are_limited_per_user(client, signed_in):
    # Bodies are invalid on purpose: the limit runs before validation, and no email is sent.
    codes = _statuses(lambda: client.post("/collaborators", json={}, headers=signed_in), 12)
    assert codes == [422] * 10 + [429, 429]


def test_property_and_finance_model_routes_are_limited_per_user(client, signed_in):
    def codes(path, times):
        return _statuses(lambda: client.post(path, json={}, headers=signed_in), times)

    assert codes("/properties/", 21) == [422] * 20 + [429]
    assert codes("/me/finance-chat", 21) == [422] * 20 + [429]
