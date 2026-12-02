"""Sign-in hardening: OAuth state, verified email, no token in the URL,
short-lived tokens, refresh rotation and sign-out (audit M2 and M3)."""
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import jwt
from pydantic import ValidationError

from app.config import Settings, settings
from tests.conftest import sign_up
from app.models import RefreshToken, SignInCode, User
from app.routers.auth import OAUTH_COOKIE
from app.security import (
    JWT_AUDIENCE,
    JWT_ISSUER,
    create_access_token,
    decode_access_claims,
    hash_opaque_token,
)
from app.services.google_oauth import google_oauth_service

EMAIL = "user@example.com"
PASSWORD = "correct horse battery"

GOOGLE_IDENTITY = {
    "sub": "google-sub-1",
    "email": "g.user@example.com",
    "email_verified": True,
    "name": "G User",
    "picture": "https://example.com/p.png",
}


@pytest.fixture()
def register(client, verification_emails):
    def _register(client, email=EMAIL, password=PASSWORD):
        response = sign_up(client, verification_emails, email, password)
        assert response.status_code == 200, response.text
        return response.json()
    return _register


def unverified_claims(token):
    return jwt.decode(token, options={"verify_signature": False})


def bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def query(location):
    return {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}


@pytest.fixture()
def google(monkeypatch):
    """Stand in for Google: configured client, a fake code exchange and a fake ID token.

    Returns a dict the test can edit: "idinfo" is what Google would assert about
    the user, "calls" records what the backend sent to the token endpoint.
    """
    from google_auth_oauthlib.flow import Flow
    from google.oauth2 import id_token

    state = {"idinfo": dict(GOOGLE_IDENTITY), "calls": []}
    monkeypatch.setattr(google_oauth_service, "client_id", "test-client-id")
    monkeypatch.setattr(google_oauth_service, "client_secret", "test-client-secret")

    def fake_fetch_token(self, **kwargs):
        state["calls"].append(kwargs)
        self.oauth2session.token = {"access_token": "at", "id_token": "fake-id-token"}

    monkeypatch.setattr(Flow, "fetch_token", fake_fetch_token)
    monkeypatch.setattr(
        Flow, "credentials", property(lambda self: type("C", (), {"id_token": "fake-id-token"})())
    )
    monkeypatch.setattr(id_token, "verify_oauth2_token", lambda *a, **k: dict(state["idinfo"]))
    return state


def start_google(client):
    """GET /auth/google. Returns the state Google would echo back."""
    response = client.get("/auth/google", follow_redirects=False)
    assert response.status_code in (302, 307)
    params = query(response.headers["location"])
    return params, response


def finish_google(client, state, code="google-auth-code"):
    return client.get(
        "/auth/google/callback", params={"code": code, "state": state}, follow_redirects=False
    )


def google_sign_in(client):
    """Whole Google flow. Returns the token response."""
    params, _ = start_google(client)
    callback = finish_google(client, params["state"])
    code = query(callback.headers["location"])["auth_code"]
    exchange = client.post("/auth/google/exchange", json={"code": code})
    assert exchange.status_code == 200, exchange.text
    return exchange.json()


# --- M2: OAuth state and PKCE ---

def test_google_login_sends_state_and_pkce_and_sets_httponly_cookie(client, google):
    params, response = start_google(client)
    assert len(params["state"]) >= 32
    assert params["code_challenge_method"] == "S256"
    assert params["code_challenge"]
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{OAUTH_COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    # The verifier stays in the cookie. It must not appear in the URL.
    verifier = client.cookies.get(OAUTH_COOKIE).split(".", 1)[1]
    assert verifier not in response.headers["location"]


def test_each_google_login_gets_a_new_state(client, google):
    first, _ = start_google(client)
    second, _ = start_google(client)
    assert first["state"] != second["state"]


def test_callback_without_state_cookie_is_rejected(client, google, db_session):
    """Login CSRF: a callback URL opened in a browser that did not start the sign-in."""
    params, _ = start_google(client)
    client.cookies.clear()  # the victim's browser has no cookie from the attacker's start
    response = finish_google(client, params["state"])
    assert query(response.headers["location"]) == {"auth_error": "invalid_state"}
    assert google["calls"] == []  # the code was never sent to Google
    assert db_session.query(User).count() == 0


def test_callback_with_wrong_or_missing_state_is_rejected(client, google, db_session):
    start_google(client)
    wrong = finish_google(client, "not-the-state")
    assert query(wrong.headers["location"]) == {"auth_error": "invalid_state"}

    start_google(client)
    missing = client.get("/auth/google/callback", params={"code": "c"}, follow_redirects=False)
    assert query(missing.headers["location"]) == {"auth_error": "invalid_state"}
    assert google["calls"] == []
    assert db_session.query(User).count() == 0


def test_state_cannot_be_replayed(client, google):
    params, _ = start_google(client)
    assert "auth_code" in query(finish_google(client, params["state"]).headers["location"])
    # The cookie was cleared by the first callback.
    again = finish_google(client, params["state"])
    assert query(again.headers["location"]) == {"auth_error": "invalid_state"}


def test_callback_sends_the_pkce_verifier_to_google(client, google):
    start_google(client)
    verifier = client.cookies.get(OAUTH_COOKIE).split(".", 1)[1]
    state = client.cookies.get(OAUTH_COOKIE).split(".", 1)[0]
    finish_google(client, state)
    assert google["calls"] == [{"code": "google-auth-code", "code_verifier": verifier}]


def test_google_denied_still_redirects_with_error(client, google):
    response = client.get("/auth/google/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert query(response.headers["location"]) == {"auth_error": "access_denied"}


# --- M2: no token in the URL ---

def test_callback_redirect_carries_a_code_not_a_token(client, google):
    params, _ = start_google(client)
    location = finish_google(client, params["state"]).headers["location"]
    assert location.startswith(settings.frontend_url + "/?")
    assert set(query(location)) == {"auth_code"}
    assert "access_token" not in location
    assert "eyJ" not in location  # no JWT of any kind


def test_sign_in_code_works_once(client, google, db_session):
    params, _ = start_google(client)
    code = query(finish_google(client, params["state"]).headers["location"])["auth_code"]
    # Stored hashed, never in the clear.
    assert db_session.query(SignInCode).one().code_hash == hash_opaque_token(code)

    first = client.post("/auth/google/exchange", json={"code": code})
    assert first.status_code == 200
    assert client.get("/auth/me", headers=bearer(first.json())).json()["email"] == GOOGLE_IDENTITY["email"]

    second = client.post("/auth/google/exchange", json={"code": code})
    assert second.status_code == 401
    assert db_session.query(SignInCode).count() == 0


def test_expired_or_unknown_sign_in_code_is_rejected(client, google, db_session):
    params, _ = start_google(client)
    code = query(finish_google(client, params["state"]).headers["location"])["auth_code"]
    db_session.query(SignInCode).update({"expires_at": datetime.utcnow() - timedelta(seconds=1)})
    db_session.commit()
    assert client.post("/auth/google/exchange", json={"code": code}).status_code == 401
    assert client.post("/auth/google/exchange", json={"code": "made-up"}).status_code == 401


# --- M2: email_verified and account matching ---

@pytest.mark.parametrize("claim", [False, None, "true"])
def test_unverified_google_email_is_refused(client, google, db_session, claim):
    google["idinfo"]["email_verified"] = claim
    if claim is None:
        del google["idinfo"]["email_verified"]
    params, _ = start_google(client)
    response = finish_google(client, params["state"])
    assert query(response.headers["location"]) == {"auth_error": "email_not_verified"}
    assert db_session.query(User).count() == 0


def test_unverified_google_email_cannot_take_over_an_existing_account(client, google, db_session, register):
    register(client, email=GOOGLE_IDENTITY["email"])
    google["idinfo"]["email_verified"] = False
    params, _ = start_google(client)
    response = finish_google(client, params["state"])
    assert query(response.headers["location"]) == {"auth_error": "email_not_verified"}
    assert db_session.query(User).one().google_id is None


def test_first_google_sign_in_creates_the_user(client, google, db_session):
    tokens = google_sign_in(client)
    me = client.get("/auth/me", headers=bearer(tokens)).json()
    assert me["email"] == GOOGLE_IDENTITY["email"]
    assert db_session.query(User).one().google_id == GOOGLE_IDENTITY["sub"]


def test_returning_user_is_matched_on_google_id_even_if_email_changed(client, google, db_session):
    first = client.get("/auth/me", headers=bearer(google_sign_in(client))).json()
    google["idinfo"]["email"] = "renamed@example.com"
    second = client.get("/auth/me", headers=bearer(google_sign_in(client))).json()
    assert second["id"] == first["id"]
    assert db_session.query(User).count() == 1


def test_verified_google_email_links_to_existing_password_account(client, google, db_session, register):
    """A password account whose owner confirmed the email can start using Google
    with the same address, and keeps its password."""
    register(client, email=GOOGLE_IDENTITY["email"])
    google_sign_in(client)
    user = db_session.query(User).one()
    assert user.google_id == GOOGLE_IDENTITY["sub"]
    assert user.password_hash  # the password still works
    assert client.post(
        "/auth/login", json={"email": GOOGLE_IDENTITY["email"], "password": PASSWORD}
    ).status_code == 200


def test_google_identity_cannot_take_an_account_linked_to_another_google_id(client, google, db_session):
    google_sign_in(client)
    google["idinfo"]["sub"] = "a-different-google-account"
    params, _ = start_google(client)
    response = finish_google(client, params["state"])
    assert query(response.headers["location"]) == {"auth_error": "invalid_token"}
    assert db_session.query(User).one().google_id == GOOGLE_IDENTITY["sub"]


# --- M3: token contents and lifetime ---

def test_access_token_is_short_lived_and_has_standard_claims(client, register):
    tokens = register(client)
    claims = unverified_claims(tokens["access_token"])
    assert claims["iss"] == JWT_ISSUER
    assert claims["aud"] == JWT_AUDIENCE
    assert claims["ver"] == 0
    assert claims["exp"] - claims["iat"] == settings.access_token_minutes * 60 == 30 * 60
    assert tokens["expires_in"] == 30 * 60
    assert jwt.get_unverified_header(tokens["access_token"])["alg"] == "HS256"


def test_expired_access_token_is_rejected(client, db_session, register):
    register(client)
    user = db_session.query(User).one()
    expired = create_access_token(user.id, user.token_version, expires_delta=timedelta(seconds=-1))
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def _forged(user, **overrides):
    now = datetime.utcnow()
    claims = {
        "sub": str(user.id), "ver": 0, "iat": now, "exp": now + timedelta(minutes=5),
        "iss": JWT_ISSUER, "aud": JWT_AUDIENCE,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return claims


@pytest.mark.parametrize("overrides", [
    {"iss": "someone-else"},
    {"aud": "another-app"},
    {"aud": None},
    {"iss": None},
    {"ver": None},
    {"exp": None},
])
def test_token_with_wrong_or_missing_claims_is_rejected(client, db_session, overrides, register):
    register(client)
    user = db_session.query(User).one()
    token = jwt.encode(_forged(user, **overrides), settings.jwt_secret, algorithm="HS256")
    assert decode_access_claims(token) is None
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_old_style_token_without_new_claims_is_rejected(client, db_session, register):
    """A 7-day token issued before this change must stop working."""
    register(client)
    user = db_session.query(User).one()
    old = jwt.encode(
        {"sub": str(user.id), "exp": datetime.utcnow() + timedelta(days=7)},
        settings.jwt_secret, algorithm="HS256",
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401


@pytest.mark.parametrize("algorithm", ["HS384", "HS512"])
def test_only_hs256_is_accepted_whatever_the_environment_says(client, db_session, monkeypatch, algorithm, register):
    register(client)
    user = db_session.query(User).one()
    monkeypatch.setattr(settings, "jwt_algorithm", algorithm)
    token = jwt.encode(_forged(user), settings.jwt_secret, algorithm=algorithm)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_unsigned_token_is_rejected(client, db_session, register):
    import base64, json
    register(client)
    user = db_session.query(User).one()
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d, default=str).encode()).rstrip(b"=").decode()
    claims = _forged(user)
    claims["iat"] = int(claims["iat"].timestamp()); claims["exp"] = int(claims["exp"].timestamp())
    token = f"{enc({'alg': 'none', 'typ': 'JWT'})}.{enc(claims)}."
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_another_secret_is_rejected(client, db_session, register):
    register(client)
    user = db_session.query(User).one()
    token = jwt.encode(_forged(user), "x" * 40, algorithm="HS256")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def _settings(**overrides):
    values = dict(plaid_client_id="x", plaid_secret="x", encryption_key="x", jwt_secret="s" * 32)
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_short_jwt_secret_stops_startup():
    with pytest.raises(ValidationError, match="at least 32 bytes"):
        _settings(jwt_secret="s" * 31)
    assert _settings(jwt_secret="s" * 32).jwt_secret == "s" * 32


# --- M3: inactive users ---

def test_inactive_user_is_locked_out_everywhere(client, db_session, register):
    tokens = register(client)
    assert client.get("/auth/me", headers=bearer(tokens)).status_code == 200

    db_session.query(User).update({"is_active": False})
    db_session.commit()

    assert client.get("/auth/me", headers=bearer(tokens)).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).status_code == 401


def test_inactive_user_cannot_sign_in_with_google(client, google, db_session):
    google_sign_in(client)
    db_session.query(User).update({"is_active": False})
    db_session.commit()
    params, _ = start_google(client)
    response = finish_google(client, params["state"])
    assert "auth_error" in query(response.headers["location"])


# --- M3: refresh rotation ---

def test_refresh_returns_a_working_new_pair_and_retires_the_old_refresh_token(client, db_session, register):
    tokens = register(client)
    assert db_session.query(RefreshToken).one().token_hash == hash_opaque_token(tokens["refresh_token"])

    response = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert response.status_code == 200
    renewed = response.json()
    assert renewed["refresh_token"] != tokens["refresh_token"]
    assert client.get("/auth/me", headers=bearer(renewed)).json()["email"] == EMAIL
    # A second refresh with the new token keeps the session going.
    assert client.post("/auth/refresh", json={"refresh_token": renewed["refresh_token"]}).status_code == 200


def test_replayed_refresh_token_ends_that_session_only(client, db_session, register):
    session_a = register(client)
    session_b = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()

    renewed = client.post("/auth/refresh", json={"refresh_token": session_a["refresh_token"]}).json()
    # The old token shows up again: someone has a copy.
    replay = client.post("/auth/refresh", json={"refresh_token": session_a["refresh_token"]})
    assert replay.status_code == 401
    # The token that replaced it is dead too.
    assert client.post("/auth/refresh", json={"refresh_token": renewed["refresh_token"]}).status_code == 401
    # The other sign-in is untouched.
    assert client.post("/auth/refresh", json={"refresh_token": session_b["refresh_token"]}).status_code == 200


def test_refresh_does_not_extend_the_session_past_its_original_end(client, db_session, register):
    tokens = register(client)
    original_end = db_session.query(RefreshToken).one().expires_at
    assert timedelta(days=6, hours=23) < original_end - datetime.utcnow() <= timedelta(days=7)
    renewed = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).json()
    row = db_session.query(RefreshToken).filter(
        RefreshToken.token_hash == hash_opaque_token(renewed["refresh_token"])
    ).one()
    assert row.expires_at == original_end


def test_expired_or_unknown_refresh_token_is_rejected(client, db_session, register):
    tokens = register(client)
    db_session.query(RefreshToken).update({"expires_at": datetime.utcnow() - timedelta(seconds=1)})
    db_session.commit()
    assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": "made-up"}).status_code == 401
    assert client.post("/auth/refresh", json={}).status_code == 422


def test_an_access_token_is_not_a_refresh_token(client, register):
    tokens = register(client)
    assert client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]}).status_code == 401


# --- M3: sign-out ---

def test_logout_revokes_access_and_refresh_tokens_on_every_session(client, db_session, register):
    session_a = register(client)
    session_b = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()

    assert client.post("/auth/logout", headers=bearer(session_a)).status_code == 200

    for tokens in (session_a, session_b):
        assert client.get("/auth/me", headers=bearer(tokens)).status_code == 401
        assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert db_session.query(User).one().token_version == 1


def test_logout_of_one_session_keeps_the_others_signed_in(client, db_session, register):
    """Idle sign-out on one device must not sign the user out everywhere."""
    session_a = register(client)
    session_b = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()

    response = client.post(
        "/auth/logout", headers=bearer(session_a),
        json={"all_sessions": False, "refresh_token": session_a["refresh_token"]},
    )
    assert response.status_code == 200

    # Session A is fully dead.
    assert client.get("/auth/me", headers=bearer(session_a)).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": session_a["refresh_token"]}).status_code == 401
    # Session B's old access token is dead, but it refreshes and carries on.
    assert client.get("/auth/me", headers=bearer(session_b)).status_code == 401
    renewed = client.post("/auth/refresh", json={"refresh_token": session_b["refresh_token"]})
    assert renewed.status_code == 200
    assert client.get("/auth/me", headers=bearer(renewed.json())).status_code == 200


def test_single_session_logout_cannot_revoke_another_users_session(client, register):
    alice = register(client, email="alice@example.com")
    bob = register(client, email="bob@example.com")
    client.post(
        "/auth/logout", headers=bearer(alice),
        json={"all_sessions": False, "refresh_token": bob["refresh_token"]},
    )
    assert client.get("/auth/me", headers=bearer(bob)).status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": bob["refresh_token"]}).status_code == 200


def test_logout_requires_a_valid_token(client):
    assert client.post("/auth/logout").status_code == 401
    assert client.post("/auth/logout", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_sign_in_after_logout_works(client, register):
    tokens = register(client)
    client.post("/auth/logout", headers=bearer(tokens))
    again = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert again.status_code == 200
    assert unverified_claims(again.json()["access_token"])["ver"] == 1
    assert client.get("/auth/me", headers=bearer(again.json())).json()["email"] == EMAIL


def test_logout_of_one_user_does_not_affect_another(client, register):
    alice = register(client, email="alice@example.com")
    bob = register(client, email="bob@example.com")
    client.post("/auth/logout", headers=bearer(alice))
    assert client.get("/auth/me", headers=bearer(bob)).status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": bob["refresh_token"]}).status_code == 200
