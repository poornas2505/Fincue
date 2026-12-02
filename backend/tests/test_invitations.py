"""L4: invitations work end to end while only hashes are stored."""
import pytest


@pytest.fixture
def sent(monkeypatch):
    """Capture the invitation email instead of sending it."""
    from app.services.email_service import email_service

    captured = {}

    def fake_send(**kwargs):
        captured.update(kwargs)
        return True

    monkeypatch.setattr(email_service, "send_collaborator_invitation", fake_send)
    return captured


def _invite(client_as, owner, email):
    response = client_as(owner).post("/collaborators", json={"email": email, "access_level": "viewer"})
    assert response.status_code == 200, response.text
    return response.json()


def test_token_and_code_are_not_stored_in_plaintext(db, make_user, client_as, sent):
    from app.models import CollaborationInvitation

    owner = make_user("owner@example.com")
    _invite(client_as, owner, "friend@example.com")

    row = db.query(CollaborationInvitation).one()
    assert sent["invitation_token"] and sent["invitation_code"]
    assert row.token != sent["invitation_token"]
    assert row.code != sent["invitation_code"]
    assert len(row.token) == 64 and len(row.code) == 64


@pytest.mark.parametrize("field", ["token", "code"])
def test_invited_user_can_accept_with_link_token_or_code(db, make_user, client_as, sent, field):
    from app.models import Collaborator

    owner = make_user("owner@example.com")
    friend = make_user("friend@example.com")
    _invite(client_as, owner, friend.email)

    response = client_as(friend).post("/collaborators/accept", json={field: sent[f"invitation_{field}"]})
    assert response.status_code == 200, response.text
    assert response.json()["owner_email"] == owner.email
    collaboration = db.query(Collaborator).one()
    assert (collaboration.owner_id, collaboration.collaborator_id) == (owner.id, friend.id)


def test_stored_hash_cannot_be_used_to_accept(db, make_user, client_as, sent):
    from app.models import CollaborationInvitation, Collaborator

    owner = make_user("owner@example.com")
    friend = make_user("friend@example.com")
    _invite(client_as, owner, friend.email)
    row = db.query(CollaborationInvitation).one()

    # Someone who read the table has the hashes, not the secrets.
    for body in ({"token": row.token}, {"code": row.code}, {"token": "wrong"}, {"code": "000000"}):
        if body.get("code") == sent["invitation_code"]:
            continue
        response = client_as(friend).post("/collaborators/accept", json=body)
        assert response.status_code == 400, body
    assert db.query(Collaborator).count() == 0


def test_invitation_for_another_email_is_refused(db, make_user, client_as, sent):
    owner = make_user("owner@example.com")
    stranger = make_user("stranger@example.com")
    _invite(client_as, owner, "friend@example.com")

    response = client_as(stranger).post("/collaborators/accept", json={"token": sent["invitation_token"]})
    assert response.status_code == 403


def test_capitals_in_either_address_do_not_stop_an_invitation(db, make_user, client_as, sent):
    """Addresses are one account whatever their capitals, for invitations too."""
    from app.models import Collaborator, CollaborationInvitation

    owner = make_user("owner@example.com")
    friend = make_user("Old.Friend@Example.com")  # stored before addresses were lowercased
    _invite(client_as, owner, "OLD.friend@example.COM")
    assert db.query(CollaborationInvitation).one().collaborator_email == "old.friend@example.com"

    response = client_as(friend).post("/collaborators/accept", json={"token": sent["invitation_token"]})
    assert response.status_code == 200, response.text
    assert db.query(Collaborator).one().collaborator_id == friend.id

    # The same person cannot be invited twice under another spelling.
    again = client_as(owner).post("/collaborators", json={"email": "old.FRIEND@example.com", "access_level": "viewer"})
    assert again.status_code == 400


def test_cannot_invite_yourself_under_another_spelling(make_user, client_as, sent):
    owner = make_user("Owner@Example.com")
    response = client_as(owner).post("/collaborators", json={"email": "owner@example.com", "access_level": "viewer"})
    assert response.status_code == 400
