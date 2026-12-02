"""Webhook handler."""
from fastapi import APIRouter, Request, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EventLog, Item
from app.worker import sync_transactions_task, sync_investments_task
from app.config import settings

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/plaid")
async def handle_plaid_webhook(request: Request, db: Session = Depends(get_db)):
    """Handle Plaid webhooks."""
    body = await request.body()
    
    # TODO: Verify webhook signature if enabled
    # signature = request.headers.get('plaid-verification')
    
    payload = await request.json()
    
    webhook_type = payload.get('webhook_type')
    webhook_code = payload.get('webhook_code')
    plaid_item_id = payload.get('item_id')  # This is Plaid's item_id
    
    # Log webhook
    event = EventLog(
        event=f'webhook_{webhook_type}_{webhook_code}',
        payload=payload
    )
    db.add(event)
    db.commit()
    
    # Map Plaid item_id to our database Item
    if not plaid_item_id:
        return {'acknowledged': True, 'error': 'No item_id in webhook'}
    
    item = db.query(Item).filter(Item.plaid_item_id == plaid_item_id).first()
    if not item:
        # Item not found - might be from different environment or deleted
        return {'acknowledged': True, 'error': f'Item not found for plaid_item_id: {plaid_item_id}'}
    
    db_item_id = str(item.id)
    
    # Handle different webhook types
    if webhook_type == 'TRANSACTIONS':
        if webhook_code in ['INITIAL_UPDATE', 'HISTORICAL_UPDATE', 'DEFAULT_UPDATE']:
            # Enqueue transaction sync job
            # Backfill on initial/historical, lighter on default
            backfill_days = 730 if webhook_code in ['INITIAL_UPDATE', 'HISTORICAL_UPDATE'] else 90
            sync_transactions_task.delay(db_item_id, backfill_days)
        elif webhook_code == 'TRANSACTIONS_REMOVED':
            # We rely on /transactions/sync to mark removed items; next sync will reconcile
            sync_transactions_task.delay(db_item_id, 0)
    
    elif webhook_type == 'HOLDINGS':
        if webhook_code == 'DEFAULT_UPDATE':
            sync_investments_task.delay(db_item_id, False)
    
    elif webhook_type == 'INVESTMENTS_TRANSACTIONS':
        if webhook_code == 'DEFAULT_UPDATE':
            sync_investments_task.delay(db_item_id, False)
    
    elif webhook_type == 'ITEM':
        if webhook_code == 'ERROR':
            # TODO: Handle item error (e.g., re-auth required)
            pass
    
    return {'acknowledged': True}

