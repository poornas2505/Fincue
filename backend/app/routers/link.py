"""Link flow endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from datetime import datetime
import logging

from app.database import get_db
from app.errors import log_error_reference
from app.models import User, Item, Account, Balance, EventLog
from app.schemas import LinkTokenRequest, LinkTokenResponse, LinkExchangeRequest, LinkExchangeResponse
from app.plaid_client import plaid_client
from app.security import encryption
from app.services.duplicate_guard import duplicate_guard
from app.services.account_replacement import note_missing_accounts, stale_accounts_from_read
from app.services.transaction_sync import transaction_sync_service
from app.routers.auth import get_current_user
from app.worker import sync_transactions_task, sync_investments_task

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/link", tags=["link"])


@router.post("/token", response_model=LinkTokenResponse)
def create_link_token(
    request: LinkTokenRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create Plaid Link token. Supports update mode for reconnecting existing items."""
    access_token = None

    if request.update_mode and request.item_id:
        item = db.query(Item).filter(
            Item.id == request.item_id,
            Item.user_id == current_user.id,
            Item.status == 'active'
        ).first()

        if not item:
            raise HTTPException(
                status_code=404,
                detail="Connection not found or already removed. Try removing and adding the account again."
            )

        try:
            access_token = encryption.decrypt(item.access_token_enc, item.user_id)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail="This connection can no longer be updated. Please remove it and add the account again."
            ) from e

    try:
        result = plaid_client.create_link_token(
            user_id=str(current_user.id),
            user_name=current_user.name,
            update_mode_access_token=access_token,
        )
    except Exception as e:
        reference = log_error_reference(logger, "Plaid link token creation failed", e)
        raise HTTPException(
            status_code=502,
            detail=f"Could not create link token. Reference: {reference}",
        ) from e

    return result


@router.post("/exchange", response_model=LinkExchangeResponse)
def exchange_public_token(
    request: LinkExchangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Exchange public token and create Item."""
    institution_id = request.metadata.get('institution', {}).get('institution_id')
    
    # Before checking duplicates, mark any existing items with invalid tokens as inactive
    # This allows reconnection of accounts that need relinking
    if institution_id:
        existing_items = db.query(Item).filter(
            Item.user_id == current_user.id,
            Item.institution_id == institution_id,
            Item.status == 'active'
        ).all()
        
        for existing_item in existing_items:
            # Check if token is invalid (needs relinking)
            try:
                encryption.decrypt(existing_item.access_token_enc, existing_item.user_id)
            except Exception:
                # Token is invalid - mark item as inactive to allow reconnection
                existing_item.status = 'removed'
                for account in existing_item.accounts:
                    account.is_active = False
                db.flush()
    
    # Validate metadata to prevent duplicates (now that invalid items are marked inactive)
    duplicate_error = duplicate_guard.validate_link_metadata(
        db, current_user.id, request.metadata
    )
    
    if duplicate_error:
        raise HTTPException(status_code=409, detail=duplicate_error)
    
    # Exchange token
    exchange_result = plaid_client.exchange_public_token(request.public_token)
    access_token = exchange_result['access_token']
    plaid_item_id = exchange_result['item_id']
    
    # Get account details
    accounts_result = plaid_client.get_accounts(access_token)
    
    # Create Item
    item = Item(
        user_id=current_user.id,
        institution_id=institution_id,
        plaid_item_id=plaid_item_id,
        access_token_enc=encryption.encrypt(access_token, current_user.id),
        status='active'
    )
    db.add(item)
    db.flush()
    
    # Create Accounts
    for acc_data in accounts_result['accounts']:
        # Convert enum values to strings
        acc_type = acc_data.get('type')
        acc_subtype = acc_data.get('subtype')
        if hasattr(acc_type, 'value'):
            acc_type = acc_type.value
        if hasattr(acc_subtype, 'value'):
            acc_subtype = acc_subtype.value
        
        # Set default account_holder_name to user's first_name or name
        account_holder_name = current_user.first_name or current_user.name
        
        account = Account(
            item_id=item.id,
            institution_id=institution_id,
            provider_account_id=acc_data['account_id'],
            name=acc_data.get('name'),
            account_holder_name=account_holder_name,
            mask=acc_data.get('mask'),
            type=str(acc_type) if acc_type else None,
            subtype=str(acc_subtype) if acc_subtype else None,
            persistent_account_id=acc_data.get('persistent_account_id'),
            is_active=True
        )
        db.add(account)
        db.flush()
        
        # Create initial balance
        balances = acc_data.get('balances', {})
        if balances:
            balance = Balance(
                account_pk=account.id,
                as_of=datetime.utcnow(),
                current=balances.get('current'),
                available=balances.get('available'),
                credit_limit=balances.get('limit')
            )
            db.add(balance)
    
    # Log event
    event = EventLog(
        user_id=current_user.id,
        item_id=item.id,
        event='item_created',
        payload={
            'institution_id': institution_id,
            'accounts_count': len(accounts_result['accounts'])
        }
    )
    db.add(event)
    
    db.commit()
    
    # Auto-sync transactions and investments using Celery
    # Use tier-based backfill: Pro users get 2 years (730 days), Basic/Plus get 3 months (90 days)
    # Link token already requests 730 days, so Plaid has the data; we just sync what's appropriate for the tier
    backfill_days = 730 if current_user.tier == 'Pro' else 90
    
    # For new items, Plaid needs time to process (30-60 seconds)
    # Schedule immediate sync, and for Pro users also schedule a retry after 60 seconds
    # to ensure we get full 2-year history once Plaid has processed the item
    sync_transactions_task.delay(str(item.id), backfill_days=backfill_days)
    if current_user.tier == 'Pro' and backfill_days > 90:
        # Schedule a retry after 60 seconds for Pro users to fetch full history
        # This handles the case where PRODUCT_NOT_READY occurs on first sync
        sync_transactions_task.apply_async(
            args=[str(item.id), backfill_days],
            countdown=60  # Retry after 60 seconds
        )
    
    sync_investments_task.delay(str(item.id), force_refresh=False)
    
    return {
        'item_id': item.id,
        'accounts_count': len(accounts_result['accounts'])
    }


def _plaid_text(value):
    if hasattr(value, 'value'):
        return value.value
    return str(value) if value else None


@router.post("/items/{item_id}/refresh-accounts")
def refresh_item_accounts(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Add accounts Plaid now returns and download history for those new accounts.

    Existing accounts are left in place. The connection's sync bookmark is not cleared.
    """
    item = db.query(Item).filter(
        Item.id == item_id,
        Item.user_id == current_user.id,
        Item.status == 'active'
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Connection not found")

    try:
        access_token = encryption.decrypt(item.access_token_enc, item.user_id)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail="This connection can no longer be updated. Existing account data was not changed."
        ) from e

    try:
        accounts_result = plaid_client.get_accounts(access_token)
    except Exception as e:
        reference = log_error_reference(logger, "Plaid account read failed", e)
        raise HTTPException(
            status_code=502,
            detail=(
                "Could not read accounts from Plaid. Existing account data was not changed. "
                f"Reference: {reference}"
            ),
        ) from e

    existing_accounts = db.query(Account).filter(Account.item_id == item.id).all()
    known_provider_ids = {account.provider_account_id for account in existing_accounts}
    returned_provider_ids = set()
    added = 0
    added_provider_ids = []

    for acc_data in accounts_result.get('accounts', []):
        provider_id = acc_data.get('account_id')
        if not provider_id:
            continue
        returned_provider_ids.add(provider_id)
        if provider_id in known_provider_ids:
            continue

        account = Account(
            item_id=item.id,
            institution_id=item.institution_id,
            provider_account_id=provider_id,
            name=acc_data.get('name'),
            account_holder_name=current_user.first_name or current_user.name,
            mask=acc_data.get('mask'),
            type=_plaid_text(acc_data.get('type')),
            subtype=_plaid_text(acc_data.get('subtype')),
            persistent_account_id=acc_data.get('persistent_account_id'),
            is_active=True
        )
        try:
            with db.begin_nested():
                db.add(account)
                db.flush()
                balances = acc_data.get('balances') or {}
                if balances:
                    db.add(Balance(
                        account_pk=account.id,
                        as_of=datetime.utcnow(),
                        current=balances.get('current'),
                        available=balances.get('available'),
                        credit_limit=balances.get('limit')
                    ))
        except IntegrityError:
            # A conflicting row already holds this history. Leave it untouched.
            continue
        known_provider_ids.add(provider_id)
        added += 1
        added_provider_ids.append(provider_id)

    note_missing_accounts(db, existing_accounts, returned_provider_ids)
    stale_accounts = stale_accounts_from_read(db, existing_accounts, returned_provider_ids)
    preserved = [
        account.mask for account in existing_accounts
        if account.provider_account_id not in returned_provider_ids
    ]
    db.add(EventLog(
        user_id=current_user.id,
        item_id=item.id,
        event='accounts_refreshed',
        payload={'added': added, 'preserved_masks': preserved}
    ))
    backfill_days = 730 if current_user.tier == 'Pro' else 90
    item_pk = item.id
    db.commit()

    transactions_added = 0
    if added_provider_ids:
        try:
            backfill = transaction_sync_service.backfill_account_transactions(
                db, item_pk, added_provider_ids, backfill_days
            )
            transactions_added = backfill.get('added', 0)
        except Exception as e:
            reference = log_error_reference(logger, "Backfill for a newly added account failed", e)
            raise HTTPException(
                status_code=502,
                detail=(
                    "The new card was saved, but its past transactions could not be downloaded. "
                    f"Reference: {reference}"
                ),
            ) from e

    return {
        'added': added,
        'preserved_masks': preserved,
        'stale_accounts': stale_accounts,
        'transactions_added': transactions_added,
    }


@router.delete("/items/{item_id}")
def remove_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove an Item."""
    item = db.query(Item).filter(
        Item.id == item_id,
        Item.user_id == current_user.id
    ).first()
    
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    
    # Try to call Plaid to remove (gracefully handle failures)
    try:
        access_token = encryption.decrypt(item.access_token_enc, item.user_id)
        plaid_client.remove_item(access_token)
    except Exception as e:
        # Log but don't fail - the item might be from a different environment
        # or already removed from Plaid
        print(f"Warning: Failed to remove item from Plaid: {e}")
    
    # Soft delete: mark inactive
    item.status = 'removed'
    for account in item.accounts:
        account.is_active = False
    
    # Log event
    event = EventLog(
        user_id=current_user.id,
        item_id=item.id,
        event='item_removed',
        payload={'institution_id': item.institution_id}
    )
    db.add(event)
    
    db.commit()
    
    return {'removed': True}

