"""Authentication endpoints."""
import hmac
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Header, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from typing import Optional
from uuid import UUID

from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas import UserCreate, UserLogin, UserResponse, TokenResponse, RefreshRequest, LogoutRequest, SignInCodeExchange, UpdateNameRequest, UpdateFirstNameRequest, UpdateLocationRequest
from app.security import decode_access_claims, hash_password, verify_password
from app.services import sessions
from app.services.google_oauth import google_oauth_service, EmailNotVerifiedError
from app.services.location_service import location_service

router = APIRouter(prefix="/auth", tags=["auth"])


# Holds the OAuth state and PKCE verifier between /auth/google and its callback.
OAUTH_COOKIE = "beewise_oauth"
OAUTH_COOKIE_SECONDS = 600


def _token_response(user: User, db: Session) -> dict:
    """The one place sign-in and sign-up build their token response:
    a short-lived access token plus a rotating refresh token."""
    return sessions.start_session(db, user)


@router.post("/register", response_model=TokenResponse)
def register(user_data: UserCreate, db: Session = Depends(get_db)):
    """Create an account with an email and password, and sign it in."""
    existing = db.query(User).filter(User.email == user_data.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(
        email=user_data.email,
        name=user_data.name,
        password_hash=hash_password(user_data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return _token_response(user, db)


@router.post("/login", response_model=TokenResponse)
def login(credentials: UserLogin, db: Session = Depends(get_db)):
    """Sign in with an email and password. Never creates an account."""
    user = db.query(User).filter(User.email == credentials.email).first()

    # Always run the hash check, and give one answer for every failure, so the
    # response does not reveal whether the email has an account.
    password_ok = verify_password(credentials.password, user.password_hash if user else None)
    if not user or not password_ok or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid email or password")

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


@router.post("/upgrade", response_model=dict)
def upgrade_tier(
    request: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Upgrade user tier and trigger full history sync if upgrading to Pro."""
    from app.models import Item
    from app.worker import sync_transactions_task
    
    tier = request.get('tier')
    if not tier or tier not in ['Basic', 'Plus', 'Pro']:
        raise HTTPException(status_code=400, detail="Tier must be Basic, Plus, or Pro")
    
    old_tier = current_user.tier
    
    # Don't allow downgrades via this endpoint (use admin panel for that)
    tier_order = ['Basic', 'Plus', 'Pro']
    if tier_order.index(tier) <= tier_order.index(old_tier):
        raise HTTPException(
            status_code=400, 
            detail=f"Cannot downgrade from {old_tier} to {tier}. Please contact support."
        )
    
    # Update tier
    current_user.tier = tier
    db.commit()
    
    sync_triggered = False
    message = f"Successfully upgraded to {tier} tier!"
    
    # If upgrading to Pro, trigger full transaction history sync for all items
    active_items = []
    if tier == 'Pro':
        active_items = db.query(Item).filter(
            Item.user_id == current_user.id,
            Item.status == 'active'
        ).all()
        
        if active_items:
            # Clear cursors to force full re-sync from beginning
            # This ensures we get all historical transactions that were filtered for Basic/Plus users
            for item in active_items:
                item.cursor = None
            
            db.commit()
            
            # Trigger sync with large backfill (730 days = 2 years)
            # This will sync all available transaction history
            for item in active_items:
                sync_transactions_task.delay(str(item.id), backfill_days=730)
            
            sync_triggered = True
            message += " Full transaction history is being synced in the background. This may take several minutes depending on your account history."
    
    return {
        'success': True,
        'tier': tier,
        'message': message,
        'sync_triggered': sync_triggered,
        'items_syncing': len(active_items) if tier == 'Pro' else 0
    }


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
        raise HTTPException(
            status_code=503,
            detail=f"Google OAuth error: {str(e)}. Check backend/.env (GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI) and that the redirect URI matches Google Cloud Console.",
        )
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


@router.get("/location/zipcode/{zipcode}")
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

