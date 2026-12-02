"""Sign-in sessions: access and refresh token pairs, rotation and revocation."""
from datetime import datetime, timedelta
from typing import Optional
import uuid

from sqlalchemy.orm import Session

from app.config import settings
from app.models import RefreshToken, SignInCode, User
from app.security import create_access_token, hash_opaque_token, new_opaque_token

# A one-time sign-in code only has to survive one redirect.
SIGN_IN_CODE_SECONDS = 60


def _token_pair(user: User, refresh_token: str) -> dict:
    return {
        "access_token": create_access_token(user.id, user.token_version),
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "refresh_token": refresh_token,
    }


def _add_refresh_token(db: Session, user: User, family_id, expires_at: datetime) -> str:
    token = new_opaque_token()
    db.add(RefreshToken(
        user_id=user.id,
        family_id=family_id,
        token_hash=hash_opaque_token(token),
        expires_at=expires_at,
    ))
    return token


def start_session(db: Session, user: User) -> dict:
    """Issue the token pair for a fresh sign-in."""
    now = datetime.utcnow()
    # Housekeeping: drop this user's refresh tokens that can no longer be used.
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
        RefreshToken.expires_at < now,
    ).delete(synchronize_session=False)
    token = _add_refresh_token(
        db, user, uuid.uuid4(), now + timedelta(days=settings.refresh_token_days)
    )
    db.commit()
    return _token_pair(user, token)


def rotate_session(db: Session, refresh_token: str) -> Optional[dict]:
    """Swap a refresh token for a new pair. None means the caller must sign in again.

    The new refresh token keeps the original expiry, so a session ends a fixed
    time after sign-in however often it is refreshed.
    """
    now = datetime.utcnow()
    row = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == hash_opaque_token(refresh_token))
        .with_for_update()
        .first()
    )
    if not row:
        return None

    if row.revoked_at is not None:
        # A token that was already replaced is being replayed. Treat the whole
        # session as stolen and end it.
        db.query(RefreshToken).filter(
            RefreshToken.family_id == row.family_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)
        db.commit()
        return None

    user = db.query(User).filter(User.id == row.user_id).first()
    if row.expires_at <= now or not user or not user.is_active:
        row.revoked_at = now
        db.commit()
        return None

    row.revoked_at = now
    token = _add_refresh_token(db, user, row.family_id, row.expires_at)
    db.commit()
    return _token_pair(user, token)


def end_all_sessions(db: Session, user: User) -> None:
    """Sign the user out everywhere: every access and refresh token stops working."""
    user.token_version = (user.token_version or 0) + 1
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
        RefreshToken.revoked_at.is_(None),
    ).update({"revoked_at": datetime.utcnow()}, synchronize_session=False)
    db.commit()


def end_session(db: Session, user: User, refresh_token: str) -> None:
    """End one sign-in session. Access tokens cannot be told apart by session,
    so all of them are invalidated; the user's other sessions get new ones with
    their own refresh tokens, which stay valid."""
    row = db.query(RefreshToken).filter(
        RefreshToken.token_hash == hash_opaque_token(refresh_token),
        RefreshToken.user_id == user.id,
    ).first()
    user.token_version = (user.token_version or 0) + 1
    if row:
        db.query(RefreshToken).filter(
            RefreshToken.family_id == row.family_id,
            RefreshToken.revoked_at.is_(None),
        ).update({"revoked_at": datetime.utcnow()}, synchronize_session=False)
    db.commit()


def create_sign_in_code(db: Session, user: User) -> str:
    """Create the single-use code that the browser exchanges for tokens."""
    now = datetime.utcnow()
    db.query(SignInCode).filter(SignInCode.expires_at < now).delete(synchronize_session=False)
    code = new_opaque_token()
    db.add(SignInCode(
        code_hash=hash_opaque_token(code),
        user_id=user.id,
        expires_at=now + timedelta(seconds=SIGN_IN_CODE_SECONDS),
    ))
    db.commit()
    return code


def redeem_sign_in_code(db: Session, code: str) -> Optional[User]:
    """Return the user for a valid code and consume it. A code works once."""
    code_hash = hash_opaque_token(code)
    row = db.query(SignInCode).filter(SignInCode.code_hash == code_hash).first()
    if not row:
        return None
    user_id, expires_at = row.user_id, row.expires_at
    # The delete is the claim: of two concurrent requests only one removes the row.
    claimed = db.query(SignInCode).filter(SignInCode.code_hash == code_hash).delete(
        synchronize_session=False
    )
    db.commit()
    if not claimed or expires_at <= datetime.utcnow():
        return None
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active:
        return None
    return user
