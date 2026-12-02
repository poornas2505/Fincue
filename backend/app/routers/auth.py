"""Authentication endpoints."""
import hmac
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Header, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from typing import Optional
from uuid import UUID
import logging

from app.config import settings
from app.errors import log_error_reference
from app.database import get_db
from app.models import User, email_is
from app.rate_limit import check_rate_limit, rate_limit
from app.schemas import ChangePasswordRequest, UserCreate, UserLogin, UserResponse, TokenResponse, RegistrationPending, VerifyEmailRequest, RefreshRequest, LogoutRequest, SignInCodeExchange, UpdateNameRequest, UpdateFirstNameRequest, UpdateLocationRequest
from app.security import decode_access_claims, hash_password, password_needs_rehash, verify_password
from app.services import email_verification, sessions
from app.services.google_oauth import google_oauth_service, EmailNotVerifiedError
from app.services.location_service import location_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)

# Sign-in and sign-up share one allowance per address, which slows password guessing.
_auth_rate_limit = Depends(rate_limit("auth", 5, 60))
# Sign-in attempts allowed per email address, whatever address they come from.
# This is what slows a guesser who spreads attempts over many addresses.
LOGIN_ATTEMPTS_PER_EMAIL = 10
LOGIN_ATTEMPTS_WINDOW_SECONDS = 15 * 60
# Guesses at the current password by someone holding a stolen access token.
_password_change_rate_limit = Depends(rate_limit("password-change", 5, 15 * 60, per="user"))
# Confirming and re-sending a sign-up link have their own allowance, so finishing
# a sign-up never eats into the sign-in tries.
_verify_rate_limit = Depends(rate_limit("auth_verify", 5, 60))

EMAIL_NOT_VERIFIED = (
    "Please confirm your email first. Open the link we sent you, or ask for a new one."
)


# Holds the OAuth state and PKCE verifier between /auth/google and its callback.
OAUTH_COOKIE = "beewise_oauth"
OAUTH_COOKIE_SECONDS = 600


def _token_response(user: User, db: Session) -> dict:
    """The one place sign-in and sign-up build their token response:
    a short-lived access token plus a rotating refresh token."""
    return sessions.start_session(db, user)


@router.post("/register", response_model=RegistrationPending, dependencies=[_auth_rate_limit])
def register(user_data: UserCreate, db: Session = Depends(get_db)):
    """Start a password sign-up. The account exists, and can sign in, only
    after the emailed link is confirmed at POST /auth/verify-email."""
    # The answer is the same whether or not the address already has an account.
    # The owner of the address learns which from the email.
    email_sent = email_verification.start_registration(
        db, user_data.email, user_data.name, user_data.password
    )
    return {"verification_required": True, "email_sent": email_sent}


@router.post("/verify-email", response_model=TokenResponse, dependencies=[_verify_rate_limit])
def verify_email(body: VerifyEmailRequest, db: Session = Depends(get_db)):
    """Confirm a sign-up link with the sign-up password, create the account and sign it in."""
    try:
        user = email_verification.complete_registration(db, body.token, body.password)
    except email_verification.LinkInvalid:
        raise HTTPException(
            status_code=400,
            detail="This link is invalid or has expired. Please sign up again.",
        )
    except email_verification.WrongPassword:
        raise HTTPException(
            status_code=401,
            detail="That is not the password this sign-up was made with.",
        )
    except email_verification.AlreadyRegistered:
        raise HTTPException(
            status_code=409,
            detail="This email already has an account. Please sign in.",
        )
    return _token_response(user, db)


@router.post("/verify-email/resend", dependencies=[_verify_rate_limit])
def resend_verification(credentials: UserLogin, db: Session = Depends(get_db)):
    """Email a fresh sign-up link. The answer is the same whether or not a
    sign-up with this email and password is waiting."""
    email_verification.resend(db, credentials.email, credentials.password)
    return {"success": True}


@router.post("/login", response_model=TokenResponse, dependencies=[_auth_rate_limit])
def login(credentials: UserLogin, db: Session = Depends(get_db)):
    """Sign in with an email and password. Never creates an account."""
    # Counted before the password check, and for unknown emails too, so the
    # answer does not reveal whether the email has an account.
    check_rate_limit(
        "login-email",
        credentials.email.strip().lower(),
        LOGIN_ATTEMPTS_PER_EMAIL,
        LOGIN_ATTEMPTS_WINDOW_SECONDS,
    )

    user = db.query(User).filter(email_is(User.email, credentials.email)).first()

    # Always run the hash check, and give one answer for every failure, so the
    # response does not reveal whether the email has an account.
    password_ok = verify_password(credentials.password, user.password_hash if user else None)
    if not user and email_verification.find_pending(db, credentials.email, credentials.password):
        # Only someone who knows the sign-up password learns that it is waiting.
        raise HTTPException(status_code=403, detail=EMAIL_NOT_VERIFIED)
    if not user or not password_ok or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if password_needs_rehash(user.password_hash):
        # Stored with an older, cheaper cost. Saved by the commit in start_session.
        user.password_hash = hash_password(credentials.password)

    return _token_response(user, db)


def get_current_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
) -> User:
    """Dependency to get current user from JWT."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    token = authorization.split(" ")[1]
    claims = decode_access_claims(token)

    if not claims:
        raise HTTPException(status_code=401, detail="Invalid token")
    user_id, token_version = claims

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    # Signed out since this token was issued, or the account was deactivated.
    if token_version != (user.token_version or 0) or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid token")

    return user


@router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    """Swap a refresh token for a new access and refresh token. Each refresh token works once."""
    tokens = sessions.rotate_session(db, body.refresh_token)
    if not tokens:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    return tokens


@router.post("/logout")
def logout(
    body: Optional[LogoutRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Sign out. Every access token issued to this user stops working at once.

    By default every refresh token is revoked too, so all devices are signed
    out. With all_sessions=false only the session that owns refresh_token ends.
    """
    body = body or LogoutRequest()
    if body.all_sessions or not body.refresh_token:
        sessions.end_all_sessions(db, current_user)
    else:
        sessions.end_session(db, current_user, body.refresh_token)
    return {"success": True}


@router.get("/me", response_model=UserResponse)
def get_current_user_info(current_user: User = Depends(get_current_user)):
    """Get current user info."""
    return current_user


@router.post("/password", response_model=TokenResponse, dependencies=[_password_change_rate_limit])
def change_password(
    body: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Change the password. Needs the current one, and signs out every other device.

    Returns a new token pair for the caller, because the old tokens stop working.
    Accounts that only sign in with Google have no password to change, and none
    can be added here: an access token alone must not be enough to add a new
    way into the account.
    """
    if not current_user.password_hash:
        raise HTTPException(status_code=400, detail="This account signs in with Google and has no password.")
    # 400 rather than 401: the caller is signed in, and the web client treats
    # 401 as an expired session.
    if not verify_password(body.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if hmac.compare_digest(body.new_password.encode(), body.current_password.encode()):
        raise HTTPException(status_code=400, detail="The new password must be different from the current one")

    current_user.password_hash = hash_password(body.new_password)
    sessions.end_all_sessions(db, current_user)
    return _token_response(current_user, db)


# There is deliberately no self-service tier route here. Tiers map to paid
# plans and a Pro upgrade queues a 730-day Plaid backfill, so a tier only
# changes through the admin route (PATCH /admin/users/{user_id}/tier).


@router.get("/google/status")
def google_oauth_status():
    """Check if Google OAuth is configured (for frontend to show a helpful message)."""
    configured = bool(
        getattr(settings, "google_client_id", None)
        and getattr(settings, "google_client_secret", None)
    )
    return {"configured": configured}


def _oauth_cookie_secure() -> bool:
    return settings.google_redirect_uri.lower().startswith("https://")


def _auth_error_redirect(reason: str) -> RedirectResponse:
    response = RedirectResponse(url=f"{settings.frontend_url}/?{urlencode({'auth_error': reason})}")
    response.delete_cookie(OAUTH_COOKIE, path="/")
    return response


@router.get("/google")
async def google_login():
    """Redirect to Google OAuth consent screen. Requires GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."""
    try:
        url, state, code_verifier = google_oauth_service.get_authorization_url()
    except ValueError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        reference = log_error_reference(logger, "Building the Google sign-in URL failed", e)
        raise HTTPException(
            status_code=503,
            detail=(
                "Google sign-in is not available. Check backend/.env (GOOGLE_CLIENT_ID, "
                "GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI) and that the redirect URI matches "
                f"Google Cloud Console. Reference: {reference}"
            ),
        ) from e
    response = RedirectResponse(url=url)
    # Bind this sign-in to this browser. Lax lets the cookie come back on the
    # top-level redirect from Google and nowhere else cross-site.
    response.set_cookie(
        OAUTH_COOKIE,
        f"{state}.{code_verifier}",
        max_age=OAUTH_COOKIE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_oauth_cookie_secure(),
        path="/",
    )
    return response


@router.get("/google/callback")
async def google_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    oauth_cookie: Optional[str] = Cookie(None, alias=OAUTH_COOKIE),
    db: Session = Depends(get_db),
):
    """Finish Google sign-in and send the browser back with a single-use code.

    No token goes in the URL. The frontend exchanges the code at
    POST /auth/google/exchange.
    """
    if error:
        # User denied or error from Google
        return _auth_error_redirect("access_denied")
    if not code:
        return _auth_error_redirect("missing_code")

    # The state must match the one this browser was given when it started.
    expected_state, _, code_verifier = (oauth_cookie or "").partition(".")
    if (
        not state
        or not expected_state
        or not code_verifier
        or not hmac.compare_digest(state.encode(), expected_state.encode())
    ):
        return _auth_error_redirect("invalid_state")

    try:
        google_user_info = await google_oauth_service.verify_token(code, code_verifier)
        user = google_oauth_service.get_or_create_user(db, google_user_info)
    except EmailNotVerifiedError:
        return _auth_error_redirect("email_not_verified")
    except Exception:
        # Details stay in the server log. The browser only learns that sign-in failed.
        logger.exception("Google sign-in failed")
        return _auth_error_redirect("invalid_token")

    sign_in_code = sessions.create_sign_in_code(db, user)
    response = RedirectResponse(url=f"{settings.frontend_url}/?{urlencode({'auth_code': sign_in_code})}")
    response.delete_cookie(OAUTH_COOKIE, path="/")
    return response


@router.post("/google/exchange", response_model=TokenResponse)
def google_exchange(body: SignInCodeExchange, db: Session = Depends(get_db)):
    """Swap the single-use code from the Google callback for tokens."""
    user = sessions.redeem_sign_in_code(db, body.code)
    if not user:
        raise HTTPException(status_code=401, detail="Sign-in code is invalid or expired. Please sign in again.")
    return _token_response(user, db)


@router.put("/me/name", response_model=UserResponse)
def update_name(
    request: UpdateNameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update current user's name."""
    current_user.name = request.name
    db.commit()
    db.refresh(current_user)
    return current_user


@router.put("/me/first-name", response_model=UserResponse)
def update_first_name(
    request: UpdateFirstNameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update current user's first name."""
    current_user.first_name = request.first_name
    db.commit()
    db.refresh(current_user)
    return current_user


@router.put("/me/location", response_model=UserResponse)
def update_location(
    request: UpdateLocationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update current user's location (city, zipcode, state, country). Only US allowed for country."""
    # Validate country - only US allowed
    if request.country and request.country.upper() != 'US':
        raise HTTPException(status_code=400, detail="Only 'US' is allowed for country at this time")
    
    if request.city is not None:
        current_user.city = request.city
    if request.zipcode is not None:
        current_user.zipcode = request.zipcode
    if request.state is not None:
        current_user.state = request.state
    if request.country is not None:
        current_user.country = request.country.upper()
    
    db.commit()
    db.refresh(current_user)
    return current_user


# Each lookup is a paid OpenAI call.
_zipcode_rate_limit = Depends(rate_limit("zipcode", 20, 60, per="user"))


@router.get("/location/zipcode/{zipcode}", dependencies=[_zipcode_rate_limit])
def lookup_location_from_zipcode(
    zipcode: str,
    current_user: User = Depends(get_current_user)
):
    """Lookup city and state from a US zipcode using OpenAI."""
    result = location_service.lookup_city_state_from_zipcode(zipcode)
    
    if not result:
        raise HTTPException(
            status_code=404,
            detail=f"Could not find location information for zipcode {zipcode}"
        )
    
    return result

