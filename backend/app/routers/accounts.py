"""Account and data read endpoints."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, func, desc, case
from typing import List, Optional, Dict, Any
from datetime import datetime, date
from uuid import UUID
import logging

from app.database import get_db
from app.errors import log_error_reference
from app.models import User, Account, Balance, AccountLiability, Transaction, Holding, InvestmentTransaction, Item, EventLog, RecurringItem, Collaborator, Trip
from app.schemas import (
    AccountResponse, TransactionResponse,
    HoldingResponse, InvestmentTransactionResponse, OverviewResponse,
    FinanceHealthResponse,
    FinanceReviewResponse,
    FinanceChatRequest,
    FinanceChatResponse,
    UpdateAccountHolderNameRequest, AvailableNameOption,
    PotentialTripResponse, ConfirmTripRequest, TripResponse,
    TravelCategoryTransactionResponse, UpdateTripRequest,
    ReplacementPreview, MergeReplacementRequest,
)
from fastapi import HTTPException
from app.services.insights import insights_service
from app.services.finance_health import finance_health_note
from app.services.finance_review import latest_review
from app.services.finance_chat import finance_chat
from app.services.background_sync import background_sync_service
from app.services.dynamic_sync_service import dynamic_sync_service
from app.services.live_price_worker import live_price_worker
from app.services.trip_detection import trip_detection_service
from app.services.account_replacement import (
    keep_account_inactive,
    merge_replacement,
    preview_replacement,
    review_states_for,
)
from app.rate_limit import rate_limit
from app.routers.auth import get_current_user
from app.routers.admin import require_admin

logger = logging.getLogger(__name__)

router = APIRouter(tags=["accounts"])


def _account_last_sync_at(latest_balance, liability):
    """When this account itself was last updated, not the parent bank connection."""
    times = []
    if latest_balance is not None and latest_balance.as_of is not None:
        times.append(latest_balance.as_of)
    if liability is not None and liability.as_of is not None:
        times.append(liability.as_of)
    return max(times) if times else None


@router.get("/me/overview", response_model=OverviewResponse)
def get_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get overview dashboard data."""
    return insights_service.get_overview(db, current_user.id)


@router.get("/me/finance-review", response_model=FinanceReviewResponse)
def get_finance_review(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The latest hourly reading of the full summary catalog."""
    review = latest_review(db, current_user.id)
    if review is None:
        return FinanceReviewResponse()
    return FinanceReviewResponse(
        assessment=review.assessment,
        model=review.model,
        created_at=review.created_at,
    )


# Both routes run the local model, which is slow and uses the whole machine.
_finance_model_rate_limit = Depends(rate_limit("finance-model", 20, 60, per="user"))


@router.post("/me/finance-health", response_model=FinanceHealthResponse, dependencies=[_finance_model_rate_limit])
def get_finance_health(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Ask the local model for a health note from the overview totals."""
    return finance_health_note(db, current_user.id)


@router.post("/me/finance-chat", response_model=FinanceChatResponse, dependencies=[_finance_model_rate_limit])
def post_finance_chat(
    body: FinanceChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Answer from the finance summary, with a bounded search of this user's charges."""
    return finance_chat(db, current_user.id, body.message, body.history)


@router.get("/accounts", response_model=List[AccountResponse])
def list_accounts(
    owner: Optional[str] = None,
    institution: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all accounts (owned by user and shared via collaboration)."""
    from app.security import encryption
    
    # Get accounts owned by user
    owned_accounts = db.query(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.is_active == True
    )
    
    if institution:
        owned_accounts = owned_accounts.filter(Account.institution_id == institution)
    
    owned_accounts = owned_accounts.all()
    
    # Get accounts shared with user via collaboration
    collaborations = db.query(Collaborator).filter(
        Collaborator.collaborator_id == current_user.id,
        Collaborator.is_active == True
    ).all()
    
    shared_accounts = []
    collaborator_access = {}  # Map owner_id -> access_level
    
    for collab in collaborations:
        collaborator_access[collab.owner_id] = collab.access_level
        owner_accounts = db.query(Account).join(Item).filter(
            Item.user_id == collab.owner_id,
            Account.is_active == True
        )
        if institution:
            owner_accounts = owner_accounts.filter(Account.institution_id == institution)
        shared_accounts.extend(owner_accounts.all())
    
    # Combine and deduplicate
    all_accounts = {}
    for account in owned_accounts:
        all_accounts[account.id] = (account, True, True)  # (account, is_owner, can_edit)
    
    for account in shared_accounts:
        if account.id not in all_accounts:
            access_level = collaborator_access.get(account.item.user_id, 'viewer')
            can_edit = access_level == 'editor'
            all_accounts[account.id] = (account, False, can_edit)
    
    # Cache institution names and owner data to avoid repeated queries
    institution_name_cache = {}
    owner_cache = {}  # Cache owner user data and collaborator checks
    
    # Pre-fetch all latest balances in one query (more efficient than per-account queries)
    account_ids = [acc.id for acc, _, _ in all_accounts.values()]
    if account_ids:
        # Get latest balance for each account using a subquery
        latest_balances_subq = db.query(
            Balance.account_pk,
            func.max(Balance.as_of).label('max_as_of')
        ).filter(
            Balance.account_pk.in_(account_ids)
        ).group_by(Balance.account_pk).subquery()
        
        latest_balances = db.query(Balance).join(
            latest_balances_subq,
            and_(
                Balance.account_pk == latest_balances_subq.c.account_pk,
                Balance.as_of == latest_balances_subq.c.max_as_of
            )
        ).all()
        
        balance_map = {bal.account_pk: bal for bal in latest_balances}
        review_state_map = review_states_for(db, account_ids)
        # Pre-fetch liabilities for credit accounts (statement balance, due date, etc.)
        liability_map = {
            row.account_pk: row
            for row in db.query(AccountLiability).filter(
                AccountLiability.account_pk.in_(account_ids)
            ).all()
        }
    else:
        balance_map = {}
        liability_map = {}
        review_state_map = {}
    
    result = []
    for account, is_owner, can_edit in all_accounts.values():
        latest_balance = balance_map.get(account.id)
        
        # Check if token can be decrypted (indicates if relinking is needed)
        needs_relink = False
        try:
            encryption.decrypt(account.item.access_token_enc, account.item.user_id)
        except Exception:
            needs_relink = True
        
        # Get account holder name, defaulting to owner's first_name if not set and no collaborators
        account_holder_name = account.account_holder_name
        if not account_holder_name and is_owner:
            owner_id = account.item.user_id
            if owner_id not in owner_cache:
                # Check if owner has collaborators (only once per owner)
                has_collaborators = db.query(Collaborator).filter(
                    Collaborator.owner_id == owner_id,
                    Collaborator.is_active == True
                ).first() is not None
                
                # Get owner user data
                owner_user = db.query(User).filter(User.id == owner_id).first()
                default_name = None
                if owner_user and not has_collaborators:
                    default_name = owner_user.first_name or owner_user.name
                
                owner_cache[owner_id] = {
                    'has_collaborators': has_collaborators,
                    'default_name': default_name
                }
            
            if owner_cache[owner_id]['default_name']:
                account_holder_name = owner_cache[owner_id]['default_name']
        
        # Get institution name from Plaid API (with caching to avoid repeated calls)
        institution_id = account.institution_id
        if institution_id not in institution_name_cache:
            institution_name = None
            institution_logo = None
            
            # Try to fetch from Plaid API first (most accurate)
            try:
                from app.plaid_client import plaid_client
                institution_data = plaid_client.get_institution_by_id(institution_id)
                if institution_data and institution_data.get('name'):
                    institution_name = institution_data['name']
                    institution_logo = institution_data.get('logo')  # Base64 logo if available
            except Exception as e:
                # If Plaid API fails, try static mapping as fallback
                institution_name_map = {
                    'ins_129473': 'Etrade',
                    'ins_54': 'Robinhood',
                    'ins_14': 'Plaid Sandbox',
                    'ins_109508': 'Chase',
                    'ins_109509': 'Bank of America',
                    'ins_109510': 'Wells Fargo',
                    'ins_109511': 'Citibank',
                    'ins_109512': 'US Bank',
                    'ins_109513': 'Capital One',
                    'ins_109514': 'PNC',
                    'ins_109515': 'TD Bank',
                    'ins_109516': 'SunTrust',
                }
                institution_name = institution_name_map.get(institution_id)
            
            # Final fallback: use institution_id if we couldn't get a name
            if not institution_name:
                institution_name = institution_id
            
            institution_name_cache[institution_id] = {
                'name': institution_name,
                'logo': institution_logo
            }
        else:
            institution_name = institution_name_cache[institution_id]['name']
            institution_logo = institution_name_cache[institution_id]['logo']
        
        liability = liability_map.get(account.id)
        account_dict = {
            'id': account.id,
            'item_id': account.item_id,
            'institution_id': account.institution_id,
            'institution_name': institution_name,
            'institution_logo': institution_logo,  # Base64 encoded logo from Plaid
            'name': account.name,
            'account_holder_name': account_holder_name,
            'mask': account.mask,
            'type': account.type,
            'subtype': account.subtype,
            'is_active': account.is_active,
            'review_state': review_state_map.get(account.id),
            'currency': account.currency,
            'current_balance': latest_balance.current if latest_balance else None,
            'available_balance': latest_balance.available if latest_balance else None,
            'last_sync_at': _account_last_sync_at(latest_balance, liability),
            'needs_relink': needs_relink,
            'is_owner': is_owner,
            'can_edit': can_edit,
            'statement_balance': liability.last_statement_balance if liability else None,
            'statement_issue_date': liability.last_statement_issue_date if liability else None,
            'next_payment_due_date': liability.next_payment_due_date if liability else None,
            'minimum_payment_amount': liability.minimum_payment_amount if liability else None,
            'last_payment_amount': liability.last_payment_amount if liability else None,
            'last_payment_date': liability.last_payment_date if liability else None,
            'is_overdue': liability.is_overdue if liability else None,
        }
        result.append(account_dict)
    
    return result


@router.get("/accounts/{account_id}/replacement-preview", response_model=Optional[ReplacementPreview])
def get_replacement_preview(
    account_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Find a live account whose charges repeat a card the bank stopped returning."""
    try:
        account_uuid = UUID(account_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid account id")
    try:
        return preview_replacement(db, current_user, account_uuid)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/accounts/{account_id}/keep-inactive")
def mark_account_kept_inactive(
    account_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Keep a card that is no longer active, including every transaction on it."""
    try:
        account_uuid = UUID(account_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid account id")
    try:
        return keep_account_inactive(db, current_user, account_uuid)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/accounts/merge-replacement")
def merge_replaced_account(
    request: MergeReplacementRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Permanently keep one new account and every charge from both cards."""
    if not request.confirm_permanent:
        raise HTTPException(status_code=400, detail="This merge is permanent. Confirm it before continuing.")
    try:
        return merge_replacement(
            db,
            current_user,
            request.old_account_id,
            request.new_account_id,
            request.waived_transaction_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/items/{item_id}")
def remove_item(
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove an item and all its accounts with proper cleanup."""
    try:
        # Get the item
        item = db.query(Item).filter(
            Item.id == item_id,
            Item.user_id == current_user.id
        ).first()
        
        if not item:
            return {"error": "Item not found"}
        
        # Get all accounts for this item
        accounts = db.query(Account).filter(Account.item_id == item.id).all()
        
        # Count related data for reporting
        total_balances = 0
        total_transactions = 0
        total_holdings = 0
        total_inv_txns = 0
        total_recurring = 0
        total_event_logs = 0
        
        for account in accounts:
            # Count related data
            balances = db.query(Balance).filter(Balance.account_pk == account.id).count()
            transactions = db.query(Transaction).filter(Transaction.account_pk == account.id).count()
            holdings = db.query(Holding).filter(Holding.account_pk == account.id).count()
            inv_txns = db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).count()
            recurring = db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).count()
            
            total_balances += balances
            total_transactions += transactions
            total_holdings += holdings
            total_inv_txns += inv_txns
            total_recurring += recurring
        
        # Count event logs for this item
        total_event_logs = db.query(EventLog).filter(EventLog.item_id == item.id).count()
        
        # Delete all related data
        for account in accounts:
            # Delete related data
            db.query(Balance).filter(Balance.account_pk == account.id).delete()
            db.query(Transaction).filter(Transaction.account_pk == account.id).delete()
            db.query(Holding).filter(Holding.account_pk == account.id).delete()
            db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).delete()
            db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).delete()
            
            # Delete the account
            db.delete(account)
        
        # Delete event logs for this item
        db.query(EventLog).filter(EventLog.item_id == item.id).delete()
        
        # Delete the item
        db.delete(item)
        
        db.commit()
        
        return {
            "message": "Item and all related data removed successfully",
            "item_id": item_id,
            "institution_id": item.institution_id,
            "accounts_removed": len(accounts),
            "data_removed": {
                "balances": total_balances,
                "transactions": total_transactions,
                "holdings": total_holdings,
                "investment_transactions": total_inv_txns,
                "recurring_items": total_recurring,
                "event_logs": total_event_logs
            }
        }
        
    except Exception as e:
        db.rollback()
        reference = log_error_reference(logger, "Removing an item failed", e)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to remove item. Reference: {reference}",
        ) from e


@router.delete("/accounts/{account_id}")
def remove_account(
    account_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove a single account with proper cleanup."""
    try:
        # Get the account
        account = db.query(Account).join(Item).filter(
            Account.id == account_id,
            Item.user_id == current_user.id
        ).first()
        
        if not account:
            return {"error": "Account not found"}
        
        # Count related data
        balances = db.query(Balance).filter(Balance.account_pk == account.id).count()
        transactions = db.query(Transaction).filter(Transaction.account_pk == account.id).count()
        holdings = db.query(Holding).filter(Holding.account_pk == account.id).count()
        inv_txns = db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).count()
        recurring = db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).count()
        
        # Delete all related data
        db.query(Balance).filter(Balance.account_pk == account.id).delete()
        db.query(Transaction).filter(Transaction.account_pk == account.id).delete()
        db.query(Holding).filter(Holding.account_pk == account.id).delete()
        db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).delete()
        db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).delete()
        
        # Delete the account
        db.delete(account)
        
        db.commit()
        
        return {
            "message": "Account and all related data removed successfully",
            "account_id": account_id,
            "account_name": account.name,
            "data_removed": {
                "balances": balances,
                "transactions": transactions,
                "holdings": holdings,
                "investment_transactions": inv_txns,
                "recurring_items": recurring
            }
        }
        
    except Exception as e:
        db.rollback()
        reference = log_error_reference(logger, "Removing an account failed", e)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to remove account. Reference: {reference}",
        ) from e


@router.post("/cleanup")
def cleanup_inactive_data(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Clean up inactive accounts and orphaned data for the current user."""
    try:
        # Get inactive accounts for this user
        inactive_accounts = db.query(Account).join(Item).filter(
            Item.user_id == current_user.id,
            Account.is_active == False
        ).all()
        
        # Count related data
        total_balances = 0
        total_transactions = 0
        total_holdings = 0
        total_inv_txns = 0
        total_recurring = 0
        
        for account in inactive_accounts:
            balances = db.query(Balance).filter(Balance.account_pk == account.id).count()
            transactions = db.query(Transaction).filter(Transaction.account_pk == account.id).count()
            holdings = db.query(Holding).filter(Holding.account_pk == account.id).count()
            inv_txns = db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).count()
            recurring = db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).count()
            
            total_balances += balances
            total_transactions += transactions
            total_holdings += holdings
            total_inv_txns += inv_txns
            total_recurring += recurring
        
        # Delete inactive accounts and their data
        for account in inactive_accounts:
            db.query(Balance).filter(Balance.account_pk == account.id).delete()
            db.query(Transaction).filter(Transaction.account_pk == account.id).delete()
            db.query(Holding).filter(Holding.account_pk == account.id).delete()
            db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).delete()
            db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).delete()
            db.delete(account)
        
        # Check for orphaned items (items with no accounts)
        orphaned_items = []
        user_items = db.query(Item).filter(Item.user_id == current_user.id).all()
        
        for item in user_items:
            total_accounts = db.query(Account).filter(Account.item_id == item.id).count()
            if total_accounts == 0:
                orphaned_items.append(item)
                # Delete event logs and item
                db.query(EventLog).filter(EventLog.item_id == item.id).delete()
                db.delete(item)
        
        db.commit()
        
        return {
            "message": "Cleanup completed successfully",
            "inactive_accounts_removed": len(inactive_accounts),
            "orphaned_items_removed": len(orphaned_items),
            "data_removed": {
                "balances": total_balances,
                "transactions": total_transactions,
                "holdings": total_holdings,
                "investment_transactions": total_inv_txns,
                "recurring_items": total_recurring
            }
        }
        
    except Exception as e:
        db.rollback()
        reference = log_error_reference(logger, "Cleaning up inactive data failed", e)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to clean up. Reference: {reference}",
        ) from e


@router.get("/transactions", response_model=List[TransactionResponse])
def list_transactions(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    category: Optional[str] = Query(None),
    merchant: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    account_id: Optional[str] = Query(None, description="Filter by account ID"),
    trip_id: Optional[str] = Query(None, description="Filter by trip ID"),
    limit: Optional[int] = Query(None, le=1000),
    offset: int = Query(0, ge=0),
    all: bool = Query(False, description="Fetch all transactions (ignores limit/offset)"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List transactions. Set all=true to fetch all transactions, ignoring pagination."""
    query = db.query(Transaction).join(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.is_active == True,
        Transaction.is_removed == False
    )
    
    # Filter by trip_id if specified
    if trip_id:
        try:
            trip_uuid = UUID(trip_id)
            # Verify trip belongs to user
            trip = db.query(Trip).filter(
                Trip.id == trip_uuid,
                Trip.user_id == current_user.id
            ).first()
            if trip:
                query = query.filter(Transaction.trip_id == trip_uuid)
            else:
                # Trip doesn't exist or doesn't belong to user, return empty
                return []
        except (ValueError, TypeError):
            # Invalid UUID format, ignore the filter
            pass
    
    # Filter by account if specified
    if account_id:
        try:
            account_uuid = UUID(account_id)
            # Verify account belongs to user
            account = db.query(Account).join(Item).filter(
                Account.id == account_uuid,
                Item.user_id == current_user.id,
                Account.is_active == True
            ).first()
            if account:
                query = query.filter(Transaction.account_pk == account_uuid)
        except (ValueError, TypeError):
            # Invalid UUID format, ignore the filter
            pass
    
    # Apply tier-based date limit if user is Basic or Plus
    from datetime import timedelta
    if current_user.tier in ['Basic', 'Plus']:
        three_months_ago = datetime.utcnow() - timedelta(days=90)
        query = query.filter(Transaction.posted_at >= three_months_ago)
    
    if from_date:
        # Ensure from_date respects tier limit
        if current_user.tier in ['Basic', 'Plus']:
            tier_limit = datetime.utcnow() - timedelta(days=90)
            if datetime.combine(from_date, datetime.min.time()) < tier_limit:
                from_date = tier_limit.date()
        query = query.filter(Transaction.posted_at >= datetime.combine(from_date, datetime.min.time()))
    
    if to_date:
        query = query.filter(Transaction.posted_at <= datetime.combine(to_date, datetime.max.time()))
    
    if category:
        query = query.filter(Transaction.category.ilike(f'%{category}%'))
    
    if merchant:
        query = query.filter(Transaction.merchant_normalized.ilike(f'%{merchant}%'))
    
    if q:
        query = query.filter(
            (Transaction.merchant.ilike(f'%{q}%')) |
            (Transaction.merchant_normalized.ilike(f'%{q}%'))
        )
    
    # Sort by effective transaction date: authorized_date (pending_at) if available, else posted_at
    # Use COALESCE to prefer pending_at, fallback to posted_at
    effective_date = func.coalesce(Transaction.pending_at, Transaction.posted_at)
    query = query.order_by(desc(effective_date))
    
    # If all=True, fetch all transactions without pagination
    if all:
        transactions = query.all()
    else:
        # Use default limit if not specified
        effective_limit = limit if limit is not None else 100
        transactions = query.limit(effective_limit).offset(offset).all()
    
    def extract_location(txn: Transaction):
        """Extract location from stored fields, with fallback to raw_json."""
        # First try stored fields (safely handle if columns don't exist yet)
        try:
            city = getattr(txn, 'city', None)
            state = getattr(txn, 'state', None)
            country = getattr(txn, 'country', None)
        except Exception:
            city = state = country = None
        
        # Fallback to raw_json if fields are not populated (for old transactions or before migration)
        if not city and not state and not country:
            try:
                if txn.raw_json and isinstance(txn.raw_json, dict):
                    loc = txn.raw_json.get('location') or {}
                    city = loc.get('city')
                    state = loc.get('region') or loc.get('state')
                    country = loc.get('country')
            except Exception:
                pass
        
        return city, state, country
    
    result = []
    for txn in transactions:
        city, state, country = extract_location(txn)
        # Safely get is_online (may not exist if migration hasn't run)
        is_online = getattr(txn, 'is_online', None)
        trip_id = str(txn.trip_id) if txn.trip_id else None
        result.append({
            'id': txn.id,
            'account_pk': txn.account_pk,
            'posted_at': txn.posted_at,
            'pending_at': txn.pending_at,  # Authorized date (when transaction actually occurred)
            'amount': txn.amount,
            'merchant': txn.merchant,
            'merchant_normalized': txn.merchant_normalized,
            'category': txn.category,
            'is_pending': txn.is_pending,
            'currency': txn.currency or 'USD',
            'city': city,
            'state': state,
            'country': country,
            'is_online': is_online,
            'trip_id': trip_id
        })
    
    return result


@router.get("/holdings", response_model=List[HoldingResponse])
def list_holdings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List current holdings."""
    # Get latest holdings for each account
    subquery = db.query(
        Holding.account_pk,
        func.max(Holding.as_of).label('latest_as_of')
    ).group_by(Holding.account_pk).subquery()
    
    holdings = db.query(Holding).join(
        subquery,
        and_(
            Holding.account_pk == subquery.c.account_pk,
            Holding.as_of == subquery.c.latest_as_of
        )
    ).join(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.is_active == True
    ).all()
    
    return holdings


@router.get("/investments/portfolio")
def get_investment_portfolio(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get investment portfolio with accurate balance data."""
    # Get investment accounts with their latest balances
    investment_accounts = db.query(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.type == 'investment',
        Account.is_active == True
    ).all()
    
    # Cache institution names and logos to avoid repeated API calls
    institution_name_cache = {}
    
    portfolio_data = []
    total_balance = 0
    
    for account in investment_accounts:
        # Get latest balance
        latest_balance = db.query(Balance).filter(
            Balance.account_pk == account.id
        ).order_by(desc(Balance.as_of)).first()
        
        # Get holdings for this account
        holdings = db.query(Holding).filter(
            Holding.account_pk == account.id
        ).order_by(desc(Holding.as_of)).all()
        
        # Group holdings by symbol (remove duplicates)
        holdings_by_symbol = {}
        for holding in holdings:
            if holding.symbol not in holdings_by_symbol:
                holdings_by_symbol[holding.symbol] = holding
        
        # Get account holder name (same logic as list_accounts)
        account_holder_name = account.account_holder_name
        if not account_holder_name:
            # Check if owner has collaborators
            owner_id = account.item.user_id
            has_collaborators = db.query(Collaborator).filter(
                Collaborator.owner_id == owner_id,
                Collaborator.is_active == True
            ).first() is not None
            
            if not has_collaborators:
                # Get owner user data
                owner_user = db.query(User).filter(User.id == owner_id).first()
                if owner_user:
                    account_holder_name = owner_user.first_name or owner_user.name
        
        # Get institution name and logo (same logic as list_accounts)
        institution_id = account.institution_id
        if institution_id not in institution_name_cache:
            institution_name = None
            institution_logo = None
            
            # Try to fetch from Plaid API first (most accurate)
            try:
                from app.plaid_client import plaid_client
                institution_data = plaid_client.get_institution_by_id(institution_id)
                if institution_data and institution_data.get('name'):
                    institution_name = institution_data['name']
                    institution_logo = institution_data.get('logo')  # Base64 logo if available
            except Exception as e:
                # If Plaid API fails, try static mapping as fallback
                institution_name_map = {
                    'ins_129473': 'Etrade',
                    'ins_54': 'Robinhood',
                    'ins_14': 'Plaid Sandbox',
                    'ins_109508': 'Chase',
                    'ins_109509': 'Bank of America',
                    'ins_109510': 'Wells Fargo',
                    'ins_109511': 'Citibank',
                    'ins_109512': 'US Bank',
                    'ins_109513': 'Capital One',
                    'ins_109514': 'PNC',
                    'ins_109515': 'TD Bank',
                    'ins_109516': 'SunTrust',
                }
                institution_name = institution_name_map.get(institution_id)
            
            # Final fallback: use institution_id if we couldn't get a name
            if not institution_name:
                institution_name = institution_id
            
            institution_name_cache[institution_id] = {
                'name': institution_name,
                'logo': institution_logo
            }
        else:
            institution_name = institution_name_cache[institution_id]['name']
            institution_logo = institution_name_cache[institution_id]['logo']
        
        account_data = {
            'account_id': str(account.id),
            'account_name': account.name,
            'account_holder_name': account_holder_name,
            'account_mask': account.mask,
            'institution_id': institution_id,
            'institution_name': institution_name,
            'institution_logo': institution_logo,
            'current_balance': float(latest_balance.current) if latest_balance else 0,
            'available_balance': float(latest_balance.available) if latest_balance and latest_balance.available else None,
            'last_updated': latest_balance.as_of if latest_balance else None,
            'holdings': [
                {
                    'symbol': h.symbol,
                    'quantity': float(h.quantity) if h.quantity else 0,
                    'price': float(h.price) if h.price else 0,
                    'value': float(h.value) if h.value else 0,
                    'cost_basis': float(h.cost_basis) if h.cost_basis else None,
                    'asset_class': h.asset_class,
                    'as_of': h.as_of,
                    # Live price fields
                    'live_price': float(h.live_price) if h.live_price else None,
                    'live_change': float(h.live_change) if h.live_change else None,
                    'live_change_percent': float(h.live_change_percent) if h.live_change_percent else None,
                    'live_value': float(h.live_value) if h.live_value else None,
                    'live_updated': h.live_updated.isoformat() if h.live_updated else None,
                    'market_state': h.market_state,
                    'price_source': h.price_source
                }
                for h in holdings_by_symbol.values()
            ]
        }
        
        portfolio_data.append(account_data)
        total_balance += account_data['current_balance']
    
    return {
        'accounts': portfolio_data,
        'total_balance': total_balance,
        'total_accounts': len(investment_accounts)
    }




@router.get("/investments/sync-status")
def get_sync_status(
    current_user: User = Depends(get_current_user)
):
    """Get sync status for the current user."""
    return background_sync_service.get_user_sync_status(str(current_user.id))


@router.post("/investments/force-sync")
def force_sync_prices(
    current_user: User = Depends(get_current_user)
):
    """Force an immediate sync of live prices."""
    return background_sync_service.force_sync_user(str(current_user.id))


@router.get("/investments/background-sync-status")
def get_background_sync_status(
    current_user: User = Depends(get_current_user)
):
    """Get overall background sync service status."""
    return background_sync_service.get_sync_status()


@router.get("/investments/dynamic-sync-status")
def get_dynamic_sync_status(
    current_user: User = Depends(get_current_user)
):
    """Get dynamic sync status with new holdings detection."""
    return dynamic_sync_service.get_dynamic_sync_status(str(current_user.id))


@router.post("/investments/refresh-holdings")
def refresh_user_holdings(
    current_user: User = Depends(get_current_user)
):
    """Force refresh holdings (useful when new accounts are added)."""
    return dynamic_sync_service.force_refresh_user_holdings(str(current_user.id))


@router.post("/investments/dynamic-sync")
def execute_dynamic_sync(
    current_user: User = Depends(get_current_user),
    batch: int = 0
):
    """Execute dynamic sync with automatic new holdings detection."""
    return dynamic_sync_service.execute_dynamic_sync(str(current_user.id), batch)


@router.get("/investments/all-users-sync-status")
def get_all_users_sync_status(
    current_user: User = Depends(require_admin)
):
    """Get sync status for all users (admin endpoint)."""
    return dynamic_sync_service.get_all_users_sync_status()


@router.get("/investments/live-worker-status")
def get_live_worker_status(
    current_user: User = Depends(require_admin)
):
    """Get live price worker status for every user (admin endpoint)."""
    return live_price_worker.get_worker_status()


@router.get("/investments/live-worker-user-status")
def get_live_worker_user_status(
    current_user: User = Depends(get_current_user)
):
    """Get live price worker status for current user."""
    return live_price_worker.get_user_sync_status(str(current_user.id))


@router.post("/investments/start-live-worker")
def start_live_worker(
    current_user: User = Depends(require_admin)
):
    """Start the live price worker (admin endpoint)."""
    import asyncio
    asyncio.create_task(live_price_worker.start_worker())
    return {"message": "Live price worker started", "status": "running"}


@router.post("/investments/stop-live-worker")
def stop_live_worker(
    current_user: User = Depends(require_admin)
):
    """Stop the live price worker (admin endpoint)."""
    asyncio.create_task(live_price_worker.stop_worker())
    return {"message": "Live price worker stopped", "status": "stopped"}


@router.get("/investments/transactions", response_model=List[InvestmentTransactionResponse])
def list_investment_transactions(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    symbol: Optional[str] = Query(None),
    txn_type: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List investment transactions."""
    query = db.query(InvestmentTransaction).join(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.is_active == True
    )
    
    if from_date:
        query = query.filter(InvestmentTransaction.trade_date >= from_date)
    
    if to_date:
        query = query.filter(InvestmentTransaction.trade_date <= to_date)
    
    if symbol:
        query = query.filter(InvestmentTransaction.symbol.ilike(f'%{symbol}%'))
    
    if txn_type:
        query = query.filter(InvestmentTransaction.txn_type == txn_type)
    
    query = query.order_by(desc(InvestmentTransaction.trade_date))
    
    inv_txns = query.limit(limit).offset(offset).all()
    
    return inv_txns


@router.put("/accounts/{account_id}/holder-name", response_model=AccountResponse)
def update_account_holder_name(
    account_id: UUID,
    request: UpdateAccountHolderNameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update account holder name. Only owners and editors can update."""
    account = db.query(Account).join(Item).filter(
        Account.id == account_id,
        Account.is_active == True
    ).first()
    
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    # Check if user owns the account
    is_owner = account.item.user_id == current_user.id
    
    # Check if user is a collaborator with editor access
    is_editor = False
    if not is_owner:
        collaboration = db.query(Collaborator).filter(
            Collaborator.owner_id == account.item.user_id,
            Collaborator.collaborator_id == current_user.id,
            Collaborator.is_active == True,
            Collaborator.access_level == 'editor'
        ).first()
        is_editor = collaboration is not None
    
    if not is_owner and not is_editor:
        raise HTTPException(status_code=403, detail="You do not have permission to edit this account")
    
    account.account_holder_name = request.account_holder_name
    db.commit()
    db.refresh(account)
    
    # Get latest balance
    latest_balance = db.query(Balance).filter(
        Balance.account_pk == account.id
    ).order_by(desc(Balance.as_of)).first()
    
    return {
        'id': account.id,
        'item_id': account.item_id,
        'institution_id': account.institution_id,
        'name': account.name,
        'account_holder_name': account.account_holder_name,
        'mask': account.mask,
        'type': account.type,
        'subtype': account.subtype,
        'is_active': account.is_active,
        'currency': account.currency,
        'current_balance': latest_balance.current if latest_balance else None,
        'available_balance': latest_balance.available if latest_balance else None,
        'last_sync_at': latest_balance.as_of if latest_balance else None,
        'needs_relink': False,
        'is_owner': is_owner,
        'can_edit': is_owner or is_editor
    }


@router.get("/accounts/{account_id}/available-names", response_model=List[AvailableNameOption])
def get_available_account_holder_names(
    account_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get list of available names for account holder dropdown (owner's first_name + collaborators' first_names)."""
    account = db.query(Account).join(Item).filter(
        Account.id == account_id,
        Account.is_active == True
    ).first()
    
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    # Check if user has access to this account
    is_owner = account.item.user_id == current_user.id
    is_collaborator = False
    if not is_owner:
        collaboration = db.query(Collaborator).filter(
            Collaborator.owner_id == account.item.user_id,
            Collaborator.collaborator_id == current_user.id,
            Collaborator.is_active == True
        ).first()
        is_collaborator = collaboration is not None
    
    if not is_owner and not is_collaborator:
        raise HTTPException(status_code=403, detail="You do not have access to this account")
    
    result = []
    
    # Add owner's first_name
    owner_user = db.query(User).filter(User.id == account.item.user_id).first()
    if owner_user and owner_user.first_name:
        result.append({
            'name': owner_user.first_name,
            'relationship_type': None
        })
    
    # Add collaborators' first_names (excluding Financial Advisors)
    collaborations = db.query(Collaborator).filter(
        Collaborator.owner_id == account.item.user_id,
        Collaborator.is_active == True,
        Collaborator.relationship_type != 'Financial Advisor'
    ).all()
    
    for collab in collaborations:
        collaborator_user = db.query(User).filter(User.id == collab.collaborator_id).first()
        if collaborator_user and collaborator_user.first_name:
            result.append({
                'name': collaborator_user.first_name,
                'relationship_type': collab.relationship_type
            })
    
    return result




@router.get("/insights/monthly-balances")
def get_monthly_balances(
    months: int = Query(12, le=120),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """Get monthly balance trends."""
    return insights_service.get_monthly_balances(db, current_user.id, months)


@router.get("/insights/monthly-expenses")
def get_monthly_expenses(
    months: int = Query(12, le=120),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """Get monthly expense trends."""
    return insights_service.get_monthly_expenses(db, current_user.id, months)


@router.get("/insights/category-breakdown")
def get_category_breakdown(
    start_date: date = Query(...),
    end_date: date = Query(...),
    account_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Get category breakdown for expenses."""
    account_uuid = UUID(account_id) if account_id else None
    return insights_service.get_category_breakdown(
        db, current_user.id, start_date, end_date, account_uuid
    )


@router.get("/insights/subscriptions")
def get_subscriptions(
    min_months: int = Query(6, ge=3, le=24, description="Minimum months of history to analyze"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """Detect subscriptions from recurring transactions."""
    return insights_service.get_subscriptions(db, current_user.id, min_months)


def _user_trip_transactions(db: Session, trip_id: UUID, user_id: UUID) -> List[Transaction]:
    """Transactions linked to a trip that belong to the given user's accounts."""
    return db.query(Transaction).join(Account).join(Item).filter(
        Transaction.trip_id == trip_id,
        Item.user_id == user_id
    ).all()


@router.get("/trips/potential", response_model=List[PotentialTripResponse])
def detect_potential_trips(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Detect potential trips based on transaction locations in different states."""
    potential_trips = trip_detection_service.detect_potential_trips(
        db, 
        current_user.id,
        current_user.state
    )
    return potential_trips


@router.get("/trips/travel-category", response_model=List[TravelCategoryTransactionResponse])
def detect_travel_category_transactions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Detect transactions with travel-related categories that could be trip expenses."""
    transactions = trip_detection_service.detect_travel_category_transactions(
        db,
        current_user.id
    )
    return transactions


@router.get("/trips/after-date", response_model=List[TripResponse])
def get_trips_after_date(
    after_date: date = Query(..., description="Get trips that started on or after this date"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all confirmed trips that started on or after the given date."""
    trips = trip_detection_service.get_trips_after_date(
        db,
        current_user.id,
        after_date
    )
    
    result = []
    for trip in trips:
        transactions = _user_trip_transactions(db, trip.id, current_user.id)
        total_amount = sum(abs(float(t.amount)) for t in transactions)
        
        result.append({
            'id': str(trip.id),
            'name': trip.name,
            'location': trip.location,
            'start_date': trip.start_date.isoformat(),
            'end_date': trip.end_date.isoformat(),
            'transaction_count': len(transactions),
            'total_amount': total_amount,
            'created_at': trip.created_at.isoformat() if trip.created_at else None
        })
    
    return result


@router.post("/trips/confirm", response_model=TripResponse)
def confirm_trip(
    request: ConfirmTripRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Confirm a trip and link transactions to it."""
    existing_trip_id = None
    if request.existing_trip_id:
        try:
            existing_trip_id = UUID(request.existing_trip_id)
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="Invalid existing_trip_id format")
    
    # If adding to existing trip, only need transaction_ids
    if existing_trip_id:
        try:
            trip = trip_detection_service.confirm_trip(
                db,
                current_user.id,
                '',  # location not needed
                date.today(),  # dates not needed
                date.today(),  # dates not needed
                request.transaction_ids,
                None,  # name not needed
                existing_trip_id
            )
        except ValueError:
            raise HTTPException(status_code=404, detail="Trip not found")
    else:
        # Creating new trip, need all fields
        if not request.location or not request.start_date or not request.end_date:
            raise HTTPException(
                status_code=400, 
                detail="location, start_date, and end_date are required when creating a new trip"
            )
        
        trip = trip_detection_service.confirm_trip(
            db,
            current_user.id,
            request.location,
            request.start_date,
            request.end_date,
            request.transaction_ids,
            request.name,
            None
        )
    
    # Get transaction count and total
    transactions = _user_trip_transactions(db, trip.id, current_user.id)
    total_amount = sum(abs(float(t.amount)) for t in transactions)
    
    return {
        'id': str(trip.id),
        'name': trip.name,
        'location': trip.location,
        'start_date': trip.start_date.isoformat(),
        'end_date': trip.end_date.isoformat(),
        'transaction_count': len(transactions),
        'total_amount': total_amount,
        'created_at': trip.created_at.isoformat() if trip.created_at else None
    }


@router.get("/trips", response_model=List[TripResponse])
def get_trips(
    start_date: Optional[date] = Query(None, description="Filter trips from this date"),
    end_date: Optional[date] = Query(None, description="Filter trips until this date"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get confirmed trips with expense summaries."""
    return trip_detection_service.get_trip_expenses(
        db,
        current_user.id,
        start_date,
        end_date
    )


@router.put("/trips/{trip_id}", response_model=TripResponse)
def update_trip(
    trip_id: str,
    request: UpdateTripRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update trip details (name, location, dates)."""
    try:
        trip_uuid = UUID(trip_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid trip ID format")
    
    try:
        trip = trip_detection_service.update_trip(
            db,
            current_user.id,
            trip_uuid,
            name=request.name,
            location=request.location,
            start_date=request.start_date,
            end_date=request.end_date
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    
    # Get transaction count and total
    transactions = _user_trip_transactions(db, trip.id, current_user.id)
    total_amount = sum(abs(float(t.amount)) for t in transactions)
    
    return {
        'id': str(trip.id),
        'name': trip.name,
        'location': trip.location,
        'start_date': trip.start_date.isoformat(),
        'end_date': trip.end_date.isoformat(),
        'transaction_count': len(transactions),
        'total_amount': total_amount,
        'created_at': trip.created_at.isoformat() if trip.created_at else None
    }


@router.post("/trips/{trip_id}/relink", response_model=TripResponse)
def relink_trip_transactions(
    trip_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Re-link transactions for a trip based on effective transaction dates. Useful for fixing trips with incorrect date matching."""
    try:
        trip_uuid = UUID(trip_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid trip ID format")
    
    try:
        trip = trip_detection_service.relink_trip_transactions(
            db,
            current_user.id,
            trip_uuid
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    
    # Get transaction count and total
    transactions = _user_trip_transactions(db, trip.id, current_user.id)
    total_amount = sum(abs(float(t.amount)) for t in transactions)
    
    return {
        'id': str(trip.id),
        'name': trip.name,
        'location': trip.location,
        'start_date': trip.start_date.isoformat(),
        'end_date': trip.end_date.isoformat(),
        'transaction_count': len(transactions),
        'total_amount': total_amount,
        'created_at': trip.created_at.isoformat() if trip.created_at else None
    }


@router.delete("/trips/{trip_id}/transactions/{transaction_id}")
def remove_transaction_from_trip(
    trip_id: str,
    transaction_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove a transaction from a trip."""
    try:
        trip_uuid = UUID(trip_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid trip ID format")
    
    # Verify trip belongs to user
    trip = db.query(Trip).filter(
        Trip.id == trip_uuid,
        Trip.user_id == current_user.id
    ).first()
    
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    
    # Verify transaction belongs to user and is linked to this trip
    transaction = db.query(Transaction).join(Account).join(Item).filter(
        Transaction.id == transaction_id,
        Transaction.trip_id == trip_uuid,
        Item.user_id == current_user.id
    ).first()
    
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found or not linked to this trip")
    
    # Unlink the transaction
    transaction.trip_id = None
    db.commit()
    
    return {"message": "Transaction removed from trip", "transaction_id": transaction_id}


@router.delete("/trips/{trip_id}")
def delete_trip(
    trip_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a trip and unlink all its transactions."""
    try:
        trip_uuid = UUID(trip_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid trip ID format")
    
    # Verify trip belongs to user
    trip = db.query(Trip).filter(
        Trip.id == trip_uuid,
        Trip.user_id == current_user.id
    ).first()
    
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    
    # Get all transactions linked to this trip
    transactions = _user_trip_transactions(db, trip_uuid, current_user.id)
    
    # Unlink all transactions
    for txn in transactions:
        txn.trip_id = None
    
    # Delete the trip
    db.delete(trip)
    db.commit()
    
    return {
        "message": "Trip deleted successfully",
        "unlinked_transactions": len(transactions)
    }

