"""Google Drive API: upload files using the user's stored refresh token."""
import io
from typing import Optional

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from app.config import settings
from app.security import encryption


def get_drive_service_for_user(user_id, google_refresh_token_enc) -> Optional[object]:
    """Build a Drive API service using the user's encrypted refresh token."""
    if not google_refresh_token_enc or not settings.google_client_id or not settings.google_client_secret:
        return None
    try:
        refresh_token = encryption.decrypt(google_refresh_token_enc, user_id)
    except Exception:
        return None
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/drive.file"],
    )
    creds.refresh(Request())
    service = build("drive", "v3", credentials=creds)
    return service


def upload_file_to_drive(
    user_id,
    google_refresh_token_enc,
    *,
    filename: str,
    content: bytes,
    mime_type: str = "application/octet-stream",
) -> dict:
    """
    Upload a file to the user's Google Drive (My Drive root).
    Returns the file metadata dict from Drive API, or raises on error.
    """
    service = get_drive_service_for_user(user_id, google_refresh_token_enc)
    if not service:
        raise ValueError("Google Drive is not connected. Sign in with Google and try again.")
    file_metadata = {"name": filename}
    media = MediaIoBaseUpload(
        io.BytesIO(content),
        mimetype=mime_type,
        resumable=False,
    )
    file = service.files().create(
        body=file_metadata,
        media_body=media,
        fields="id, name, webViewLink",
    ).execute()
    return file
