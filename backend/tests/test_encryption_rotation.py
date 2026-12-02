"""L4: the encryption key can be rotated, and invitation secrets are stored hashed."""
import importlib.util
import uuid
from pathlib import Path

import pytest
from cryptography.fernet import Fernet, InvalidToken

from app.config import settings
from app.security import Encryption

USER = uuid.uuid4()


def _encryption(monkeypatch, current, previous=""):
    monkeypatch.setattr(settings, "encryption_key", current)
    monkeypatch.setattr(settings, "encryption_key_previous", previous)
    return Encryption()


@pytest.fixture
def keys():
    return Fernet.generate_key().decode(), Fernet.generate_key().decode()


def test_round_trip_with_one_key(monkeypatch, keys):
    old, _ = keys
    enc = _encryption(monkeypatch, old)
    token = enc.encrypt("access-sandbox-123", USER)
    assert enc.decrypt(token, USER) == "access-sandbox-123"
    assert enc.uses_current_key(token, USER)


def test_another_users_key_cannot_decrypt(monkeypatch, keys):
    old, _ = keys
    enc = _encryption(monkeypatch, old)
    token = enc.encrypt("access-sandbox-123", USER)
    with pytest.raises(InvalidToken):
        enc.decrypt(token, uuid.uuid4())


def test_old_data_is_readable_after_rotation(monkeypatch, keys):
    old, new = keys
    token = _encryption(monkeypatch, old).encrypt("access-sandbox-123", USER)

    rotated = _encryption(monkeypatch, new, previous=old)
    assert rotated.decrypt(token, USER) == "access-sandbox-123"
    assert not rotated.uses_current_key(token, USER)
    # New writes use the new key only.
    fresh = rotated.encrypt("access-sandbox-123", USER)
    assert _encryption(monkeypatch, new).decrypt(fresh, USER) == "access-sandbox-123"


def test_old_data_is_unreadable_without_the_previous_key(monkeypatch, keys):
    old, new = keys
    token = _encryption(monkeypatch, old).encrypt("access-sandbox-123", USER)
    with pytest.raises(InvalidToken):
        _encryption(monkeypatch, new).decrypt(token, USER)


def test_invitation_hash_is_keyed_and_stable(monkeypatch, keys):
    old, new = keys
    enc = _encryption(monkeypatch, old)
    digest = enc.hash_invitation_secret("123456")
    assert digest == enc.hash_invitation_secret("123456")
    assert digest != "123456" and len(digest) == 64
    assert digest != enc.hash_invitation_secret("123457")
    # A different master key gives a different hash, so the code cannot be
    # recovered from the table by hashing all one million codes.
    rotated = _encryption(monkeypatch, new, previous=old)
    assert rotated.hash_invitation_secret("123456") != digest
    # An invitation sent before rotation still matches while the old key is listed.
    assert digest in rotated.invitation_secret_hashes("123456")


def _load_rotation_script():
    path = Path(__file__).resolve().parents[1] / "scripts" / "rotate_encryption_key.py"
    spec = importlib.util.spec_from_file_location("rotate_encryption_key", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rotation_script_reencrypts_items(db, make_user, monkeypatch, keys):
    from app import security
    from app.models import Item

    old, new = keys
    user = make_user()
    old_enc = _encryption(monkeypatch, old)
    item = Item(
        user_id=user.id,
        institution_id="ins_1",
        access_token_enc=old_enc.encrypt("access-sandbox-123", user.id),
    )
    db.add(item)
    db.commit()

    script = _load_rotation_script()
    rotated = _encryption(monkeypatch, new, previous=old)
    monkeypatch.setattr(security, "encryption", rotated)
    monkeypatch.setattr(script, "encryption", rotated)

    # Dry run reports the work and changes nothing.
    counts = script.rotate(db, execute=False)
    assert (counts["current"], counts["rotated"], counts["unreadable"]) == (0, 1, 0)
    db.refresh(item)
    assert not rotated.uses_current_key(bytes(item.access_token_enc), user.id)

    counts = script.rotate(db, execute=True)
    assert (counts["current"], counts["rotated"], counts["unreadable"]) == (0, 1, 0)
    db.refresh(item)
    # Readable with the new key alone, so the old key can now be removed.
    new_only = _encryption(monkeypatch, new)
    assert new_only.decrypt(bytes(item.access_token_enc), user.id) == "access-sandbox-123"

    counts = script.rotate(db, execute=True)
    assert (counts["current"], counts["rotated"], counts["unreadable"]) == (1, 0, 0)
