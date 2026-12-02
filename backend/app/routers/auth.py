"""Authentication endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Header, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from typing import Optional
from uuid import UUID
import logging

from app.config import settings
from app.errors import log_error_reference
from app.database import get_db
from app.models import User
from app.schemas import UserCreate, UserLogin, UserResponse, TokenResponse, UpdateNameRequest, UpdateFirstNameRequest, UpdateLocationRequest
from app.security import create_access_token, decode_access_token, hash_password, verify_password
from app.services.google_oauth import google_oauth_service
from app.services.location_service import location_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def _token_response(user: User) -> dict:
    """The one place password sign-in and sign-up build their token response."""
    return {
        "access_token": create_access_token(user.id),
        "token_type": "bearer"
    }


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

    return _token_response(user)


@router.post("/login", response_model=TokenResponse)
def login(credentials: UserLogin, db: Session = Depends(get_db)):
    """Sign in with an email and password. Never creates an account."""
    user = db.query(User).filter(User.email == credentials.email).first()

    # Always run the hash check, and give one answer for every failure, so the
    # response does not reveal whether the email has an account.
    password_ok = verify_password(credentials.password, user.password_hash if user else None)
    if not user or not password_ok:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    return _token_response(user)


def get_current_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
) -> User:
    """Dependency to get current user from JWT."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    token = authorization.split(" ")[1]
    user_id = decode_access_token(token)
    
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    
    return user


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


@router.get("/google")
async def google_login():
    """Redirect to Google OAuth consent screen. Requires GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."""
    try:
        url = google_oauth_service.get_authorization_url()
        return RedirectResponse(url=url)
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


@router.get("/google/callback")
async def google_callback(code: Optional[str] = None, error: Optional[str] = None):
    """Exchange Google auth code for user, issue JWT, redirect to frontend with token."""
    if error:
        # User denied or error from Google
        redirect_url = f"{settings.frontend_url}/?auth_error=access_denied"
        return RedirectResponse(url=redirect_url)
    if not code:
        redirect_url = f"{settings.frontend_url}/?auth_error=missing_code"
        return RedirectResponse(url=redirect_url)
    try:
        google_user_info = await google_oauth_service.verify_token(code)
        user = await google_oauth_service.get_or_create_user(google_user_info)
        token = create_access_token(user.id)
        redirect_url = f"{settings.frontend_url}/?access_token={token}"
        return RedirectResponse(url=redirect_url)
    except ValueError:
        redirect_url = f"{settings.frontend_url}/?auth_error=invalid_token"
        return RedirectResponse(url=redirect_url)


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

