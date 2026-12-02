"""Sync endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID

from app.database import get_db
from app.models import User, Item
from app.rate_limit import rate_limit
from app.schemas import SyncRequest, SyncResponse
from app.services.transaction_sync import transaction_sync_service
from app.services.investment_sync import investment_sync_service
from app.routers.auth import get_current_user

router = APIRouter(prefix="/sync", tags=["sync"])

# Every sync calls Plaid, so each user gets a shared allowance across both routes.
_sync_rate_limit = Depends(rate_limit("sync", 10, 60, per="user"))


@router.post("/transactions", response_model=SyncResponse, dependencies=[_sync_rate_limit])
def sync_transactions(
    request: SyncRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Sync transactions for an Item."""
    # Verify item belongs to user
    item = db.query(Item).filter(
        Item.id == request.item_id,
        Item.user_id == current_user.id,
        Item.status == 'active'
    ).first()
    
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    
    # Run sync
    result = transaction_sync_service.sync_transactions(
        db, request.item_id, request.backfill_days
    )
    
    return result


@router.post("/investments", response_model=SyncResponse, dependencies=[_sync_rate_limit])
def sync_investments(
    request: SyncRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Sync investments for an Item."""
    # Verify item belongs to user
    item = db.query(Item).filter(
        Item.id == request.item_id,
        Item.user_id == current_user.id,
        Item.status == 'active'
    ).first()
    
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    
    # Run sync
    result = investment_sync_service.sync_investments(
        db, request.item_id, request.force_refresh
    )
    
    return {
        'item_id': result['item_id'],
        'added': result['holdings'] + result['inv_txns'],
        'modified': 0,
        'removed': 0,
        'duration_ms': result['duration_ms']
    }

