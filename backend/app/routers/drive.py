"""Google Drive: save file to the current user's Drive."""
import base64
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.models import User
from app.routers.auth import get_current_user
from app.services.google_drive import upload_file_to_drive

router = APIRouter(prefix="/drive", tags=["drive"])


class SaveToDriveRequest(BaseModel):
    filename: str
    content_base64: str
    mime_type: str = "application/octet-stream"


@router.get("/status")
def drive_status(current_user: User = Depends(get_current_user)):
    """Return whether the current user has Google Drive connected (has refresh token)."""
    return {"connected": bool(current_user.google_refresh_token_enc)}


@router.post("/save")
def save_to_drive(
    body: SaveToDriveRequest,
    current_user: User = Depends(get_current_user),
):
    """Save a file to the current user's Google Drive. Content must be base64-encoded."""
    if not current_user.google_refresh_token_enc:
        raise HTTPException(
            status_code=400,
            detail="Google Drive is not connected. Sign in with Google to enable saving to Drive.",
        )
    try:
        content = base64.b64decode(body.content_base64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid content_base64: {e}")
    if not body.filename or not body.filename.strip():
        raise HTTPException(status_code=400, detail="filename is required")
    filename = body.filename.strip()
    try:
        file_meta = upload_file_to_drive(
            current_user.id,
            current_user.google_refresh_token_enc,
            filename=filename,
            content=content,
            mime_type=body.mime_type or "application/octet-stream",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "success": True,
        "file_id": file_meta.get("id"),
        "name": file_meta.get("name"),
        "webViewLink": file_meta.get("webViewLink"),
    }
