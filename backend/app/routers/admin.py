"""Admin endpoints for BeeWise platform management."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from typing import List, Optional
from uuid import UUID

from app.database import get_db
from app.models import User, Item, Account, Transaction
from app.schemas import UserResponse
from app.routers.auth import get_current_user
from app.config import settings

router = APIRouter(prefix="/admin", tags=["admin"])


def _admin_emails_list() -> list[str]:
    """Admin emails: default from repo (non-PII) plus optional ADMIN_EMAILS from .env (comma-separated)."""
    defaults = ["admin@beewise.com"]
    raw = (settings.admin_emails or "").strip()
    extra = [e.strip().lower() for e in raw.split(",") if e.strip()] if raw else []
    return list(dict.fromkeys([*defaults, *extra]))  # dedupe, keep order


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Require user to be an admin (check by email; list from ADMIN_EMAILS in .env)."""
    admin_emails = _admin_emails_list()
    if not admin_emails or current_user.email.lower() not in admin_emails:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user


@router.get("/users", response_model=List[dict])
def list_users(
    tier: Optional[str] = Query(None, description="Filter by tier (Basic, Plus, Pro)"),
    search: Optional[str] = Query(None, description="Search by email or name"),
    limit: int = Query(100, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """List all users with their tier and account statistics."""
    query = db.query(User)
    
    if tier:
        query = query.filter(User.tier == tier)
    
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (User.email.ilike(search_term)) |
            (User.name.ilike(search_term))
        )
    
    users = query.order_by(desc(User.created_at)).limit(limit).offset(offset).all()
    
    result = []
    for user in users:
        # Get account statistics
        items_count = db.query(func.count(Item.id)).filter(Item.user_id == user.id).scalar() or 0
        accounts_count = db.query(func.count(Account.id)).join(Item).filter(
            Item.user_id == user.id,
            Account.is_active == True
        ).scalar() or 0
        
        # Get transaction count (respecting tier limits)
        if user.tier in ['Basic', 'Plus']:
            # Only count transactions from last 3 months
            from datetime import datetime, timedelta
            three_months_ago = datetime.utcnow() - timedelta(days=90)
            transactions_count = db.query(func.count(Transaction.id)).join(Account).join(Item).filter(
                Item.user_id == user.id,
                Transaction.posted_at >= three_months_ago,
                Transaction.is_removed == False
            ).scalar() or 0
        else:
            # Pro: count all transactions
            transactions_count = db.query(func.count(Transaction.id)).join(Account).join(Item).filter(
                Item.user_id == user.id,
                Transaction.is_removed == False
            ).scalar() or 0
        
        result.append({
            'id': str(user.id),
            'email': user.email,
            'name': user.name,
            'tier': user.tier,
            'is_active': user.is_active,
            'created_at': user.created_at.isoformat() if user.created_at else None,
            'items_count': items_count,
            'accounts_count': accounts_count,
            'transactions_count': transactions_count,
        })
    
    return result


@router.get("/users/{user_id}", response_model=dict)
def get_user(
    user_id: UUID,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Get detailed information about a specific user."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Get detailed statistics
    items = db.query(Item).filter(Item.user_id == user.id).all()
    items_data = []
    for item in items:
        accounts = db.query(Account).filter(
            Account.item_id == item.id,
            Account.is_active == True
        ).all()
        items_data.append({
            'id': str(item.id),
            'institution_id': item.institution_id,
            'status': item.status,
            'created_at': item.created_at.isoformat() if item.created_at else None,
            'last_sync_at': item.last_sync_at.isoformat() if item.last_sync_at else None,
            'accounts_count': len(accounts),
        })
    
    return {
        'id': str(user.id),
        'email': user.email,
        'name': user.name,
        'tier': user.tier,
        'is_active': user.is_active,
        'created_at': user.created_at.isoformat() if user.created_at else None,
        'items': items_data,
    }


@router.patch("/users/{user_id}/tier")
def update_user_tier(
    user_id: UUID,
    tier: str = Query(..., description="Tier to set (Basic, Plus, Pro)"),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Update a user's tier."""
    if tier not in ['Basic', 'Plus', 'Pro']:
        raise HTTPException(status_code=400, detail="Tier must be Basic, Plus, or Pro")
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    old_tier = user.tier
    user.tier = tier
    db.commit()
    
    sync_triggered = False
    
    # If upgrading to Pro, trigger full transaction history sync
    if tier == 'Pro' and old_tier != 'Pro':
        from app.models import Item
        from app.worker import sync_transactions_task
        
        active_items = db.query(Item).filter(
            Item.user_id == user.id,
            Item.status == 'active'
        ).all()
        
        if active_items:
            # Clear cursors to force full re-sync from beginning
            for item in active_items:
                item.cursor = None
            db.commit()
            
            # Trigger sync with large backfill (730 days = 2 years)
            for item in active_items:
                sync_transactions_task.delay(str(item.id), backfill_days=730)
            
            sync_triggered = True
    
    # NOTE: We no longer delete transactions when downgrading
    # All transactions are stored, filtering is done at API level based on tier
    
    message = f'Tier updated from {old_tier} to {tier}'
    if sync_triggered:
        message += '. Full transaction history sync triggered for all active items.'
    
    return {
        'id': str(user.id),
        'email': user.email,
        'tier': user.tier,
        'message': message,
        'sync_triggered': sync_triggered
    }


@router.get("/stats")
def get_admin_stats(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Get platform statistics."""
    total_users = db.query(func.count(User.id)).scalar() or 0
    basic_users = db.query(func.count(User.id)).filter(User.tier == 'Basic').scalar() or 0
    plus_users = db.query(func.count(User.id)).filter(User.tier == 'Plus').scalar() or 0
    pro_users = db.query(func.count(User.id)).filter(User.tier == 'Pro').scalar() or 0
    
    total_items = db.query(func.count(Item.id)).filter(Item.status == 'active').scalar() or 0
    total_accounts = db.query(func.count(Account.id)).filter(Account.is_active == True).scalar() or 0
    total_transactions = db.query(func.count(Transaction.id)).filter(
        Transaction.is_removed == False
    ).scalar() or 0
    
    return {
        'users': {
            'total': total_users,
            'basic': basic_users,
            'plus': plus_users,
            'pro': pro_users,
        },
        'items': {
            'total': total_items,
        },
        'accounts': {
            'total': total_accounts,
        },
        'transactions': {
            'total': total_transactions,
        },
    }

