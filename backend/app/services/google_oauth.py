"""Google OAuth service for authentication."""
import base64
import hashlib
import secrets
from datetime import datetime
from typing import Dict, Any, Optional, Tuple
from google.auth.transport import requests
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow
from google.auth.exceptions import GoogleAuthError

from app.config import settings
from app.models import PendingRegistration, RefreshToken, User, email_is
from app.schemas import normalize_email
from app.security import encryption
from sqlalchemy.orm import Session

# Use full scope URLs so token response matches requested scopes (oauthlib strict check)
GOOGLE_OAUTH_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    # "https://www.googleapis.com/auth/drive.file",  # Uncomment when enabling Save to Drive
]


class EmailNotVerifiedError(ValueError):
    """Google signed the user in but has not verified their email address."""


class GoogleOAuthService:
    """Service for handling Google OAuth authentication."""
    
    def __init__(self):
        self.client_id = settings.google_client_id
        self.client_secret = settings.google_client_secret
        self.redirect_uri = settings.google_redirect_uri
        
    def _flow(self) -> Flow:
        if not self.client_id or not self.client_secret:
            raise ValueError("Google OAuth not configured")

        flow = Flow.from_client_config(
            {
                "web": {
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": [self.redirect_uri]
                }
            },
            scopes=GOOGLE_OAUTH_SCOPES
        )
        flow.redirect_uri = self.redirect_uri
        return flow

    def get_authorization_url(self) -> Tuple[str, str, str]:
        """Build the Google consent URL.

        Returns (url, state, code_verifier). The caller keeps state and
        code_verifier in the browser's cookie and checks them in the callback:
        state ties the callback to the browser that started the sign-in, and the
        PKCE verifier makes a stolen authorization code useless on its own.
        """
        flow = self._flow()
        state = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(64)
        code_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")

        authorization_url, _ = flow.authorization_url(
            access_type='offline',
            state=state,
            code_challenge=code_challenge,
            code_challenge_method="S256",
        )

        return authorization_url, state, code_verifier
    
    async def verify_token(self, code: str, code_verifier: str) -> Dict[str, Any]:
        """Exchange the authorization code and return the verified Google identity."""
        flow = self._flow()
        
        # Exchange authorization code for tokens
        flow.fetch_token(code=code, code_verifier=code_verifier)
        
        # Get user info from Google
        credentials = flow.credentials
        request = requests.Request()
        
        try:
            idinfo = id_token.verify_oauth2_token(
                credentials.id_token, request, self.client_id
            )
            # Only trust an address Google has confirmed belongs to this person.
            if idinfo.get("email_verified") is not True or not idinfo.get("email") or not idinfo.get("sub"):
                raise EmailNotVerifiedError("Google has not verified this email address")
            result = {
                "email": idinfo.get("email"),
                "name": idinfo.get("name"),
                "picture": idinfo.get("picture"),
                "google_id": idinfo.get("sub"),
            }
            # Uncomment when enabling Save to Drive: store refresh_token for Drive API
            # if getattr(credentials, "refresh_token", None):
            #     result["refresh_token"] = credentials.refresh_token
            return result
        except GoogleAuthError as e:
            raise ValueError(f"Invalid Google token: {str(e)}")
    
    @staticmethod
    def _void_pending_sign_ups(db: Session, email: str) -> None:
        # Google has just proved who owns this address, so password sign-ups
        # still waiting for their emailed link are void.
        db.query(PendingRegistration).filter(PendingRegistration.email == email).delete(
            synchronize_session=False
        )

    def get_or_create_user(self, db: Session, google_user_info: Dict[str, Any]) -> User:
        """Find the user for a verified Google identity, or create one.

        The Google account id is the identity. Email is only used the first
        time, to attach Google sign-in to an account that already exists.
        """
        email = normalize_email(google_user_info["email"])
        name = google_user_info.get("name") or ""
        picture = google_user_info.get("picture") or ""
        google_id = google_user_info["google_id"]
        # refresh_token = google_user_info.get("refresh_token")  # Uncomment when enabling Save to Drive

        now = datetime.utcnow()
        user = db.query(User).filter(User.google_id == google_id).first()

        if not user:
            user = db.query(User).filter(email_is(User.email, email)).first()
            if user and user.google_id and user.google_id != google_id:
                # The account belongs to a different Google identity.
                raise ValueError("This email is linked to a different Google account")
            if user and not user.is_active:
                raise ValueError("Account is inactive")
            if user:
                user.google_id = google_id
                if user.email_verified_at is None:
                    # Nobody ever proved they own this address, so the password
                    # may have been set by someone else. Remove it and end every
                    # session it started.
                    user.password_hash = None
                    user.token_version = (user.token_version or 0) + 1
                    db.query(RefreshToken).filter(
                        RefreshToken.user_id == user.id,
                        RefreshToken.revoked_at.is_(None),
                    ).update({"revoked_at": now}, synchronize_session=False)

        if user:
            if not user.is_active:
                raise ValueError("Account is inactive")
            user.name = name or user.name
            user.picture = picture or user.picture
            if user.email_verified_at is None:
                user.email_verified_at = now
            # if refresh_token:
            #     user.google_refresh_token_enc = encryption.encrypt(refresh_token, user.id)
            self._void_pending_sign_ups(db, email)
            db.commit()
            db.refresh(user)
            return user

        user = User(
            email=email,
            name=name,
            picture=picture,
            google_id=google_id,
            email_verified_at=now,
            is_active=True
        )
        db.add(user)
        self._void_pending_sign_ups(db, email)
        db.commit()
        db.refresh(user)
        return user


# Global instance
google_oauth_service = GoogleOAuthService()
