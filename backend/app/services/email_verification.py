"""Email verification for password sign-up.

Signing up stores a pending registration and emails a single-use link. The
account is created only when the link is confirmed together with the password
chosen at sign-up, so neither a stranger who typed the address nor the address
owner who merely clicks the link can activate somebody else's password.
"""
from datetime import datetime, timedelta
import logging
from typing import Optional
from urllib.parse import quote

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import PendingRegistration, User, email_is
from app.security import hash_opaque_token, hash_password, new_opaque_token, verify_password
from app.services.email_service import email_service

logger = logging.getLogger(__name__)

VERIFICATION_LINK_HOURS = 24
# Sign-ups kept per address. Older ones are dropped, which bounds the password
# checks a sign-in attempt can cost.
MAX_PENDING_PER_EMAIL = 3


class LinkInvalid(Exception):
    """The link is unknown, already used or expired."""


class WrongPassword(Exception):
    """The link is fine but the password is not the one chosen at sign-up."""


class AlreadyRegistered(Exception):
    """The address got an account some other way in the meantime."""


def verification_url(token: str) -> str:
    # In the fragment, so the token is not sent to any server or kept in access logs.
    return f"{settings.frontend_url}/#verify={quote(token, safe='')}"


def _send(email: str, token: str) -> bool:
    url = verification_url(token)
    if not email_service.enabled:
        # Local development has no SMTP settings. The link alone signs nobody
        # in: confirming it still takes the password.
        logger.warning("Email is not configured. Verification link for %s: %s", email, url)
        return False
    return email_service.send_verification_email(email, url, VERIFICATION_LINK_HOURS)


def _expiry() -> datetime:
    return datetime.utcnow() + timedelta(hours=VERIFICATION_LINK_HOURS)


def _tell_owner_they_have_an_account(email: str) -> bool:
    if not email_service.enabled:
        logger.warning("Email is not configured. Sign-up for an address that already has an account: %s", email)
        return False
    return email_service.send_already_registered_email(email, settings.frontend_url)


def start_registration(db: Session, email: str, name: Optional[str], password: str) -> bool:
    """Store a sign-up and email its link. Returns whether an email went out.

    An address that already has an account gets a note saying so instead, and
    nothing is stored. The caller cannot tell the two cases apart.
    """
    now = datetime.utcnow()
    # Hashed in both cases, so the answer takes equally long either way.
    password_hash = hash_password(password)
    if db.query(User).filter(email_is(User.email, email)).first():
        return _tell_owner_they_have_an_account(email)

    db.query(PendingRegistration).filter(PendingRegistration.expires_at < now).delete(
        synchronize_session=False
    )
    earlier = (
        db.query(PendingRegistration)
        .filter(PendingRegistration.email == email)
        .order_by(PendingRegistration.created_at.desc(), PendingRegistration.id)
        .all()
    )
    for row in earlier[MAX_PENDING_PER_EMAIL - 1:]:
        db.delete(row)

    token = new_opaque_token()
    db.add(PendingRegistration(
        email=email,
        name=name,
        password_hash=password_hash,
        token_hash=hash_opaque_token(token),
        expires_at=_expiry(),
    ))
    db.commit()
    return _send(email, token)


def find_pending(db: Session, email: str, password: str) -> Optional[PendingRegistration]:
    """The unexpired sign-up for this address that was made with this password."""
    rows = (
        db.query(PendingRegistration)
        .filter(
            PendingRegistration.email == email,
            PendingRegistration.expires_at > datetime.utcnow(),
        )
        .order_by(PendingRegistration.created_at.desc())
        .limit(MAX_PENDING_PER_EMAIL)
        .all()
    )
    for row in rows:
        if verify_password(password, row.password_hash):
            return row
    return None


def resend(db: Session, email: str, password: str) -> None:
    """Email a fresh link for a pending sign-up. The earlier link stops working."""
    row = find_pending(db, email, password)
    if not row:
        return
    token = new_opaque_token()
    row.token_hash = hash_opaque_token(token)
    row.expires_at = _expiry()
    db.commit()
    _send(email, token)


def complete_registration(db: Session, token: str, password: str) -> User:
    """Create the account for a confirmed link. The link works once."""
    row = (
        db.query(PendingRegistration)
        .filter(PendingRegistration.token_hash == hash_opaque_token(token))
        .first()
    )
    if not row or row.expires_at <= datetime.utcnow():
        raise LinkInvalid()
    if not verify_password(password, row.password_hash):
        raise WrongPassword()

    email = row.email
    if db.query(User).filter(email_is(User.email, email)).first():
        discard_pending(db, email)
        db.commit()
        raise AlreadyRegistered()

    user = User(
        email=email,
        name=row.name,
        password_hash=row.password_hash,
        email_verified_at=datetime.utcnow(),
    )
    db.add(user)
    discard_pending(db, email)
    try:
        db.commit()
    except IntegrityError:
        # Two confirmations raced; the other one created the account.
        db.rollback()
        raise AlreadyRegistered()
    db.refresh(user)
    return user


def discard_pending(db: Session, email: str) -> None:
    """Drop every pending sign-up for an address. The caller commits."""
    db.query(PendingRegistration).filter(PendingRegistration.email == email).delete(
        synchronize_session=False
    )
