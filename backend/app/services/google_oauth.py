"""Google OAuth service for authentication."""
from typing import Dict, Any, Optional
from google.auth.transport import requests
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow
from google.auth.exceptions import GoogleAuthError

from app.config import settings
from app.database import get_db
from app.models import User
from app.security import encryption
from sqlalchemy.orm import Session

# Use full scope URLs so token response matches requested scopes (oauthlib strict check)
GOOGLE_OAUTH_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    # "https://www.googleapis.com/auth/drive.file",  # Uncomment when enabling Save to Drive
]


class GoogleOAuthService:
    """Service for handling Google OAuth authentication."""
    
    def __init__(self):
        self.client_id = settings.google_client_id
        self.client_secret = settings.google_client_secret
        self.redirect_uri = settings.google_redirect_uri
        
    def get_authorization_url(self) -> str:
        """Get Google OAuth authorization URL."""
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
        
        authorization_url, _ = flow.authorization_url(
            access_type='offline',
        )
        
        return authorization_url
    
    async def verify_token(self, code: str) -> Dict[str, Any]:
        """Verify Google OAuth token and get user info."""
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
        
        # Exchange authorization code for tokens
        flow.fetch_token(code=code)
        
        # Get user info from Google
        credentials = flow.credentials
        request = requests.Request()
        
        try:
            idinfo = id_token.verify_oauth2_token(
                credentials.id_token, request, self.client_id
            )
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
    
    async def get_or_create_user(self, google_user_info: Dict[str, Any]) -> User:
        """Get existing user or create new user from Google OAuth."""
        email = google_user_info["email"]
        name = google_user_info.get("name", "")
        picture = google_user_info.get("picture", "")
        google_id = google_user_info["google_id"]
        # refresh_token = google_user_info.get("refresh_token")  # Uncomment when enabling Save to Drive

        db = next(get_db())
        try:
            # First, try to find existing user by email
            user = db.query(User).filter(User.email == email).first()

            if user:
                # Update user with Google ID if not already set
                if not user.google_id:
                    user.google_id = google_id
                user.name = name or user.name
                user.picture = picture or user.picture
                # if refresh_token:
                #     user.google_refresh_token_enc = encryption.encrypt(refresh_token, user.id)
                db.commit()
                db.refresh(user)
                return user

            # Create new user
            user = User(
                email=email,
                name=name,
                picture=picture,
                google_id=google_id,
                is_active=True
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            # if refresh_token:
            #     user.google_refresh_token_enc = encryption.encrypt(refresh_token, user.id)
            #     db.commit()
            #     db.refresh(user)
            return user
            
        finally:
            db.close()


# Global instance
google_oauth_service = GoogleOAuthService()
