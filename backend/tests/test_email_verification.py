"""Password sign-up creates nothing usable until the emailed link is confirmed
with the sign-up password, and Google never inherits an unproven password."""
from datetime import datetime, timedelta

import pytest

from app.models import PendingRegistration, RefreshToken, User
from app.security import hash_password
from app.services import email_verification
from app.services.email_service import email_service
from tests.conftest import link_token, sign_up
from tests.test_auth_sessions import GOOGLE_IDENTITY, google, google_sign_in  # noqa: F401  (google is a fixture)

EMAIL = "user@example.com"
PASSWORD = "correct horse battery"
ATTACKER_PASSWORD = "attacker knows this one"
VICTIM = GOOGLE_IDENTITY["email"]


def start(client, email=EMAIL, password=PASSWORD, name="User"):
    return client.post("/auth/register", json={"email": email, "password": password, "name": name})


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def verify(client, token, password=PASSWORD):
    return client.post("/auth/verify-email", json={"token": token, "password": password})


def last_token(verification_emails):
    return link_token(verification_emails[-1][1])


# --- sign-up ---

def test_sign_up_returns_no_tokens_and_creates_no_account(client, db_session, verification_emails):
    response = start(client)
    assert response.status_code == 200
    assert response.json() == {"verification_required": True, "email_sent": True}
    assert db_session.query(User).count() == 0
    assert [to for to, _ in verification_emails] == [EMAIL]


def test_only_a_hash_of_the_link_token_is_stored(client, db_session, verification_emails):
    start(client)
    token = last_token(verification_emails)
    row = db_session.query(PendingRegistration).one()
    assert token not in (row.token_hash, row.password_hash)
    assert PASSWORD not in row.password_hash
    assert len(token) >= 32


def test_sign_in_before_confirming_is_refused_with_a_clear_message(client, verification_emails):
    start(client)
    response = login(client)
    assert response.status_code == 403
    assert "confirm your email" in response.json()["detail"].lower()


def test_pending_sign_up_is_not_revealed_without_its_password(client, verification_emails):
    start(client)
    wrong = login(client, password="some other password")
    unknown = login(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid email or password"}


def test_confirming_the_link_creates_the_account_and_signs_in(client, db_session, verification_emails):
    start(client)
    response = verify(client, last_token(verification_emails))
    assert response.status_code == 200
    tokens = response.json()
    assert tokens["refresh_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.json()["email"] == EMAIL
    user = db_session.query(User).one()
    assert user.email_verified_at is not None
    assert user.name == "User"
    assert db_session.query(PendingRegistration).count() == 0
    assert login(client).status_code == 200


def test_link_works_once(client, verification_emails):
    start(client)
    token = last_token(verification_emails)
    assert verify(client, token).status_code == 200
    assert verify(client, token).status_code == 400


def test_link_needs_the_sign_up_password(client, db_session, verification_emails):
    """The owner of the address clicking a stranger's link activates nothing."""
    start(client, email=VICTIM, password=ATTACKER_PASSWORD)
    token = last_token(verification_emails)
    assert verify(client, token, password="the victim's own guess").status_code == 401
    assert db_session.query(User).count() == 0
    # A typo does not burn the link.
    assert verify(client, token, password=ATTACKER_PASSWORD).status_code == 200


def test_unknown_and_expired_links_are_refused(client, db_session, verification_emails):
    assert verify(client, "not-a-real-token").status_code == 400
    start(client)
    row = db_session.query(PendingRegistration).one()
    row.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    assert verify(client, last_token(verification_emails)).status_code == 400
    assert db_session.query(User).count() == 0
    # An expired sign-up no longer changes the sign-in answer either.
    assert login(client).status_code == 401


def test_link_lasts_24_hours(client, db_session, verification_emails):
    start(client)
    remaining = db_session.query(PendingRegistration).one().expires_at - datetime.utcnow()
    assert timedelta(hours=23, minutes=59) < remaining <= timedelta(hours=24)


def test_a_strangers_sign_up_does_not_block_or_affect_the_owners(client, db_session, verification_emails):
    start(client, email=VICTIM, password=ATTACKER_PASSWORD)
    attacker_token = last_token(verification_emails)
    assert start(client, email=VICTIM, password=PASSWORD).status_code == 200
    owner_token = last_token(verification_emails)

    assert verify(client, owner_token, password=PASSWORD).status_code == 200
    # The stranger's link died with the owner's confirmation, and their password never worked.
    assert verify(client, attacker_token, password=ATTACKER_PASSWORD).status_code == 400
    assert login(client, email=VICTIM, password=ATTACKER_PASSWORD).status_code == 401
    assert login(client, email=VICTIM, password=PASSWORD).status_code == 200
    assert db_session.query(User).count() == 1


def test_at_most_three_sign_ups_wait_per_address(client, db_session, verification_emails):
    for n in range(5):
        email_verification.start_registration(db_session, EMAIL, "User", f"password number {n}")
    assert db_session.query(PendingRegistration).count() == 3
    # The newest ones are kept.
    assert email_verification.find_pending(db_session, EMAIL, "password number 4")
    assert not email_verification.find_pending(db_session, EMAIL, "password number 0")


def test_sign_up_does_not_reveal_whether_the_address_has_an_account(client, db_session, verification_emails):
    assert sign_up(client, verification_emails, EMAIL, PASSWORD).status_code == 200
    taken = start(client, password="another password")
    free = start(client, email="free@example.com", password="another password")
    assert taken.status_code == free.status_code == 200
    assert taken.json() == free.json() == {"verification_required": True, "email_sent": True}
    # The owner is told by email, no link is issued and nothing about the account changes.
    assert verification_emails.notices == [EMAIL]
    assert [to for to, _ in verification_emails] == [EMAIL, "free@example.com"]
    assert db_session.query(PendingRegistration).filter(PendingRegistration.email == EMAIL).count() == 0
    assert login(client, password="another password").status_code == 401
    assert login(client).status_code == 200


# --- one spelling per address ---

def test_capitals_in_the_address_do_not_make_a_second_account(client, db_session, verification_emails):
    assert sign_up(client, verification_emails, "User@Example.com", PASSWORD).status_code == 200
    assert db_session.query(User).one().email == EMAIL
    assert login(client, email="USER@example.COM").status_code == 200
    # Signing up again with other capitals reaches the same account, so no link is sent.
    start(client, email="USER@EXAMPLE.COM", password=ATTACKER_PASSWORD)
    assert len(verification_emails) == 1 and verification_emails.notices == [EMAIL]
    assert db_session.query(User).count() == 1


def test_capitals_cannot_make_a_look_alike_admin(client, db_session, admin_emails, verification_emails):
    """ADMIN_EMAILS is matched without regard to capitals, so BOSS@ must be the
    same account as boss@, never a second one that inherits admin rights."""
    admin_emails("boss@example.com")
    boss = sign_up(client, verification_emails, "boss@example.com", PASSWORD)
    assert boss.status_code == 200
    # The stranger's sign-up produces no account and no tokens.
    look_alike = sign_up(client, verification_emails, "BOSS@example.com", ATTACKER_PASSWORD)
    assert "access_token" not in look_alike.json()
    assert db_session.query(User).count() == 1
    assert login(client, email="BOSS@example.com", password=ATTACKER_PASSWORD).status_code == 401
    # The real admin still gets in, however the address is typed.
    token = login(client, email="Boss@Example.com").json()["access_token"]
    assert client.get("/admin/users", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_account_stored_with_capitals_still_signs_in_and_blocks_look_alikes(client, db_session, verification_emails):
    """Rows from before addresses were lowercased keep working."""
    db_session.add(User(email="Old.User@Example.com", name="Old", password_hash=hash_password(PASSWORD),
                        email_verified_at=datetime.utcnow()))
    db_session.commit()
    assert login(client, email="old.user@example.com").status_code == 200
    assert login(client, email="Old.User@Example.com").status_code == 200
    start(client, email="old.user@example.com", password=ATTACKER_PASSWORD)
    assert verification_emails == [] and verification_emails.notices == ["old.user@example.com"]


def test_database_refuses_two_accounts_that_differ_only_in_capitals(db_session):
    from sqlalchemy.exc import IntegrityError

    db_session.add(User(email="dup@example.com", name="A"))
    db_session.commit()
    db_session.add(User(email="DUP@example.com", name="B"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_google_address_with_capitals_links_to_the_same_account(client, db_session, google, verification_emails):
    assert sign_up(client, verification_emails, VICTIM, PASSWORD).status_code == 200
    google["idinfo"]["email"] = VICTIM.upper()
    google_sign_in(client)
    user = db_session.query(User).one()
    assert user.email == VICTIM and user.google_id == GOOGLE_IDENTITY["sub"]


def test_link_confirmed_after_the_account_exists_is_refused(client, db_session, google, verification_emails):
    start(client, email=VICTIM)
    token = last_token(verification_emails)
    # The pending sign-up is slipped back in to stand for a race with Google sign-in.
    row = db_session.query(PendingRegistration).one()
    saved = dict(email=row.email, name=row.name, password_hash=row.password_hash,
                 token_hash=row.token_hash, expires_at=row.expires_at)
    google_sign_in(client)
    db_session.add(PendingRegistration(**saved))
    db_session.commit()

    assert verify(client, token).status_code == 409
    user = db_session.query(User).one()
    assert user.password_hash is None
    assert db_session.query(PendingRegistration).count() == 0


# --- re-sending the link ---

def test_resend_replaces_the_link(client, verification_emails):
    start(client)
    first = last_token(verification_emails)
    response = client.post("/auth/verify-email/resend", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    second = last_token(verification_emails)
    assert len(verification_emails) == 2 and second != first
    assert verify(client, first).status_code == 400
    assert verify(client, second).status_code == 200


def test_resend_says_the_same_and_sends_nothing_for_a_wrong_password_or_unknown_email(client, verification_emails):
    start(client)
    good = client.post("/auth/verify-email/resend", json={"email": EMAIL, "password": PASSWORD})
    wrong = client.post("/auth/verify-email/resend", json={"email": EMAIL, "password": "wrong password"})
    unknown = client.post("/auth/verify-email/resend", json={"email": "nobody@example.com", "password": PASSWORD})
    assert good.json() == wrong.json() == unknown.json() == {"success": True}
    assert good.status_code == wrong.status_code == unknown.status_code == 200
    assert len(verification_emails) == 2  # the sign-up and the one good resend


def test_confirming_and_resending_are_rate_limited(client, verification_emails):
    codes = [verify(client, f"guess-{n}").status_code for n in range(6)]
    assert codes == [400, 400, 400, 400, 400, 429]
    assert client.post(
        "/auth/verify-email/resend", json={"email": EMAIL, "password": PASSWORD}
    ).status_code == 429
    # Sign-in has its own allowance and is unaffected.
    assert login(client).status_code == 401


# --- no email settings ---

def test_without_email_settings_the_link_goes_to_the_server_log(client, monkeypatch, caplog, verification_emails):
    monkeypatch.setattr(email_service, "enabled", False)
    with caplog.at_level("WARNING", logger="app.services.email_verification"):
        response = start(client)
    assert response.json() == {"verification_required": True, "email_sent": False}
    assert verification_emails == []
    logged = [r.getMessage() for r in caplog.records if "#verify=" in r.getMessage()]
    assert len(logged) == 1 and EMAIL in logged[0]
    assert verify(client, link_token(logged[0].split(": ", 1)[1])).status_code == 200


def test_verification_email_carries_the_link_and_escapes_it(monkeypatch):
    sent = {}
    monkeypatch.undo()  # use the real template, not the recorder from conftest

    def fake_send(to_email, subject, html_body, text_body=None):
        sent.update(to=to_email, subject=subject, html=html_body, text=text_body)
        return True

    monkeypatch.setattr(email_service, "send_email", fake_send)
    url = 'http://localhost:3000/#verify=abc"><b>'
    assert email_service.send_verification_email(EMAIL, url, 24) is True
    assert sent["to"] == EMAIL
    assert url in sent["text"]
    assert '"><b>' not in sent["html"] and "&quot;&gt;&lt;b&gt;" in sent["html"]
    assert "24 hours" in sent["html"] and "24 hours" in sent["text"]


# --- Google and passwords ---

def test_pre_registering_someone_elses_address_gains_nothing(client, db_session, google, verification_emails):
    """The reported gap: a stranger signs up with the victim's address, then
    the victim signs in with Google."""
    start(client, email=VICTIM, password=ATTACKER_PASSWORD)
    attacker_token = last_token(verification_emails)
    assert db_session.query(User).count() == 0

    tokens = google_sign_in(client)
    user = db_session.query(User).one()
    assert user.google_id == GOOGLE_IDENTITY["sub"]
    assert user.password_hash is None
    assert user.email_verified_at is not None
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}).status_code == 200

    assert login(client, email=VICTIM, password=ATTACKER_PASSWORD).status_code == 401
    assert verify(client, attacker_token, password=ATTACKER_PASSWORD).status_code == 400
    assert db_session.query(User).one().password_hash is None


@pytest.fixture()
def legacy_account(client, db_session):
    """A password account from before sign-up needed the link, signed in once."""
    db_session.add(User(email=VICTIM, name="Squatter", password_hash=hash_password(ATTACKER_PASSWORD)))
    db_session.commit()
    response = login(client, email=VICTIM, password=ATTACKER_PASSWORD)
    assert response.status_code == 200  # existing accounts are not locked out
    return response.json()


def test_google_link_to_an_unverified_account_removes_its_password_and_sessions(
    client, db_session, google, legacy_account
):
    old = legacy_account
    google_sign_in(client)

    user = db_session.query(User).one()
    assert user.google_id == GOOGLE_IDENTITY["sub"]
    assert user.password_hash is None
    assert user.email_verified_at is not None
    assert login(client, email=VICTIM, password=ATTACKER_PASSWORD).status_code == 401
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {old['access_token']}"}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": old["refresh_token"]}).status_code == 401
    # The Google session made after the link is the only live one.
    live = db_session.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).count()
    assert live == 1


def test_later_google_sign_ins_work_normally_after_the_link(client, db_session, google, legacy_account):
    google_sign_in(client)
    tokens = google_sign_in(client)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}).status_code == 200
    assert db_session.query(User).count() == 1


def test_unverified_google_email_changes_nothing_on_an_unverified_account(client, db_session, google, legacy_account):
    from tests.test_auth_sessions import finish_google, query, start_google

    google["idinfo"]["email_verified"] = False
    params, _ = start_google(client)
    response = finish_google(client, params["state"])
    assert query(response.headers["location"]) == {"auth_error": "email_not_verified"}
    user = db_session.query(User).one()
    assert user.google_id is None and user.password_hash and user.email_verified_at is None


def test_verified_password_account_keeps_its_password_when_google_links(client, db_session, google, verification_emails):
    assert sign_up(client, verification_emails, VICTIM, PASSWORD).status_code == 200
    google_sign_in(client)
    user = db_session.query(User).one()
    assert user.google_id == GOOGLE_IDENTITY["sub"] and user.password_hash
    assert login(client, email=VICTIM).status_code == 200


def test_account_already_linked_to_google_is_left_alone(client, db_session, google):
    """An account made by Google before this change, with a password set by the
    operator's script, keeps both ways of signing in."""
    db_session.add(User(
        email=VICTIM, name="Owner", google_id=GOOGLE_IDENTITY["sub"],
        password_hash=hash_password(PASSWORD),
    ))
    db_session.commit()
    google_sign_in(client)
    assert db_session.query(User).one().password_hash
    assert login(client, email=VICTIM).status_code == 200
