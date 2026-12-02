"""Transaction sync service."""
import re
import json
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from uuid import UUID
from datetime import datetime, date
from decimal import Decimal

from app.models import Item, Account, Transaction, Balance, AccountLiability, EventLog, User
from datetime import timedelta
from app.plaid_client import plaid_client
from app.security import encryption
from app.services.account_replacement import note_missing_accounts
from app.services.categorization import categorization_service


class TransactionSyncService:
    """Handle transaction synchronization."""
    
    @staticmethod
    def make_json_serializable(obj: Any) -> Any:
        """Convert Plaid objects to JSON-serializable format."""
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        elif isinstance(obj, Decimal):
            return float(obj)
        elif hasattr(obj, 'to_dict'):
            # Plaid SDK v37+ objects have to_dict() method
            dict_obj = obj.to_dict()
            return TransactionSyncService.make_json_serializable(dict_obj)
        elif hasattr(obj, '__dict__'):
            # It's a regular object - convert to dict
            return {k: TransactionSyncService.make_json_serializable(v) 
                    for k, v in obj.__dict__.items() if not k.startswith('_')}
        elif isinstance(obj, dict):
            return {k: TransactionSyncService.make_json_serializable(v) 
                    for k, v in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [TransactionSyncService.make_json_serializable(item) for item in obj]
        elif obj is None or isinstance(obj, (str, int, float, bool)):
            return obj
        else:
            # Fallback: convert to string
            return str(obj)
    
    @staticmethod
    def normalize_merchant(merchant: Optional[str]) -> Optional[str]:
        """Normalize merchant names."""
        if not merchant:
            return None
        
        merchant = merchant.strip()
        
        # Common patterns
        patterns = {
            r'AMZN.*|Amazon.*': 'Amazon',
            r'UBER.*': 'Uber',
            r'LYFT.*': 'Lyft',
            r'STARBUCKS.*': 'Starbucks',
            r'WALMART.*|WMT.*': 'Walmart',
            r'TARGET.*|TGT.*': 'Target',
            r'COSTCO.*': 'Costco',
            r'WHOLE FOODS.*|WFM.*': 'Whole Foods',
            r'SHELL.*': 'Shell',
            r'CHEVRON.*': 'Chevron',
            r'EXXON.*': 'Exxon',
            r'BP .*': 'BP',
        }
        
        for pattern, normalized in patterns.items():
            if re.match(pattern, merchant, re.IGNORECASE):
                return normalized
        
        return merchant
    
    @staticmethod
    def normalize_amount(amount: float, is_expense: bool = True) -> Decimal:
        """
        Normalize transaction amount.
        Convention: expenses negative, income positive.
        Plaid returns positive for expenses, so we negate.
        """
        amount_decimal = Decimal(str(amount))
        if is_expense:
            return -abs(amount_decimal)
        return abs(amount_decimal)
    
    @staticmethod
    def parse_transaction(txn_data: Dict[str, Any], db: Session = None) -> Dict[str, Any]:
        """Parse Plaid transaction data into our format."""
        # Determine if expense or income
        amount_raw = txn_data.get('amount', 0)
        is_expense = amount_raw > 0  # Plaid convention
        
        merchant = txn_data.get('merchant_name') or txn_data.get('name')
        
        # Parse dates - handle both string and date objects
        date_val = txn_data.get('date')
        if date_val:
            if isinstance(date_val, str):
                posted_at = datetime.fromisoformat(date_val)
            elif hasattr(date_val, 'isoformat'):
                # It's a date/datetime object
                posted_at = datetime.combine(date_val, datetime.min.time()) if not isinstance(date_val, datetime) else date_val
            else:
                posted_at = None
        else:
            posted_at = None
        
        auth_date_val = txn_data.get('authorized_date')
        if auth_date_val:
            if isinstance(auth_date_val, str):
                pending_at = datetime.fromisoformat(auth_date_val)
            elif hasattr(auth_date_val, 'isoformat'):
                # It's a date/datetime object
                pending_at = datetime.combine(auth_date_val, datetime.min.time()) if not isinstance(auth_date_val, datetime) else auth_date_val
            else:
                pending_at = None
        else:
            pending_at = None
        
        # Get category from Plaid (if available)
        plaid_category = ', '.join(txn_data.get('category', [])) if txn_data.get('category') else None
        
        # Normalize amount for categorization
        normalized_amount = TransactionSyncService.normalize_amount(amount_raw, is_expense)
        merchant_normalized = TransactionSyncService.normalize_merchant(merchant)
        
        # Auto-categorize using hybrid approach (rules + AI)
        # Pass db session for dynamic loan pattern matching
        category = categorization_service.categorize_transaction(
            merchant=merchant_normalized or merchant,
            amount=normalized_amount,
            existing_category=plaid_category,
            existing_description=txn_data.get('name'),
            db=db
        )
        
        # Extract location data from Plaid transaction
        city = None
        state = None
        country = None
        
        try:
            location = txn_data.get('location')
            if location:
                # Handle both dict and object formats
                if isinstance(location, dict):
                    city = location.get('city')
                    state = location.get('region') or location.get('state')
                    country = location.get('country')
                else:
                    # Plaid SDK object
                    city = getattr(location, 'city', None)
                    state = getattr(location, 'region', None) or getattr(location, 'state', None)
                    country = getattr(location, 'country', None)
                
                # Normalize state to uppercase 2-letter code if present
                if state:
                    state = str(state).upper()[:2] if len(str(state)) >= 2 else str(state).upper()
                if city:
                    city = str(city).strip()
                if country:
                    country = str(country).strip()
        except Exception as e:
            # Log but don't fail transaction processing if location extraction fails
            pass
        
        # Detect if transaction occurred online
        is_online = None  # None = unknown, True = online, False = in-store
        
        try:
            # PRIMARY METHOD: Use Plaid's payment_channel field
            payment_channel = txn_data.get('payment_channel')
            if payment_channel:
                if payment_channel.lower() == 'online':
                    is_online = True
                elif payment_channel.lower() == 'in store':
                    is_online = False
                # If 'other', fall through to secondary methods
            
            # SECONDARY METHOD: If payment_channel is missing or 'other', use heuristics
            if is_online is None:
                has_location = bool(city or state or country)
                
                # Known online merchants/patterns
                online_patterns = [
                    'amazon', 'amzn', 'paypal', 'venmo', 'zelle', 'apple.com',
                    'google', 'netflix', 'spotify', 'uber', 'lyft', 'doordash',
                    'grubhub', 'instacart', 'shopify', '.com', 'online', 'website'
                ]
                
                merchant_lower = (merchant_normalized or merchant or '').lower()
                is_known_online = any(pattern in merchant_lower for pattern in online_patterns)
                
                # Decision logic:
                # - If has location data -> likely in-store
                # - If no location AND known online merchant -> likely online
                # - If no location AND not known online -> unknown (None)
                if has_location:
                    is_online = False  # Has location, likely in-store
                elif is_known_online:
                    is_online = True  # Known online merchant, no location
                # Otherwise leave as None (unknown)
                
        except Exception as e:
            # If detection fails, leave as None (unknown)
            pass
        
        return {
            'provider_transaction_id': txn_data['transaction_id'],
            'posted_at': posted_at,
            'pending_at': pending_at,
            'amount': normalized_amount,
            'currency': txn_data.get('iso_currency_code', 'USD'),
            'merchant': merchant,
            'merchant_normalized': merchant_normalized,
            'category': category,  # Use our categorized value
            'is_pending': txn_data.get('pending', False),
            'city': city,
            'state': state,
            'country': country,
            'is_online': is_online,
            'raw_json': TransactionSyncService.make_json_serializable(txn_data)
        }
    
    @staticmethod
    def upsert_transaction(
        db: Session,
        account_pk: UUID,
        txn_data: Dict[str, Any]
    ) -> Transaction:
        """Upsert transaction (idempotent)."""
        provider_txn_id = txn_data['provider_transaction_id']
        
        existing = db.query(Transaction).filter(
            Transaction.account_pk == account_pk,
            Transaction.provider_transaction_id == provider_txn_id
        ).first()
        
        if existing:
            # Update existing
            for key, value in txn_data.items():
                if key != 'provider_transaction_id':
                    setattr(existing, key, value)
            existing.updated_at = datetime.utcnow()
            return existing
        else:
            # Create new
            txn = Transaction(
                account_pk=account_pk,
                **txn_data
            )
            db.add(txn)
            return txn
    
    @staticmethod
    def mark_removed(
        db: Session,
        account_pk: UUID,
        provider_txn_id: str
    ):
        """Mark transaction as removed."""
        txn = db.query(Transaction).filter(
            Transaction.account_pk == account_pk,
            Transaction.provider_transaction_id == provider_txn_id
        ).first()
        
        if txn:
            txn.is_removed = True
            txn.updated_at = datetime.utcnow()
    
    @staticmethod
    def sync_account_balances(
        db: Session,
        item_id: UUID,
        access_token: str
    ) -> int:
        """Sync account balances for an Item."""
        from app.plaid_client import plaid_client
        
        try:
            # Get accounts data from Plaid
            accounts_data = plaid_client.get_accounts(access_token)
            accounts = accounts_data.get('accounts', [])
            
            # Get existing accounts for this item
            existing_accounts = db.query(Account).filter(
                Account.item_id == item_id,
                Account.is_active == True
            ).all()
            
            account_map = {acc.provider_account_id: acc for acc in existing_accounts}
            
            balance_count = 0
            
            # Update balances for each account
            for acc_data in accounts:
                provider_id = acc_data['account_id']
                if provider_id in account_map:
                    account = account_map[provider_id]
                    
                    # Get balance data
                    balances = acc_data.get('balances', {})
                    if balances:
                        # Create new balance record
                        balance = Balance(
                            account_pk=account.id,
                            current=balances.get('current'),
                            available=balances.get('available'),
                            credit_limit=balances.get('limit')
                        )
                        db.add(balance)
                        balance_count += 1
            
            return balance_count
            
        except Exception as e:
            print(f"Warning: Failed to sync balances: {e}")
            return 0
    
    @staticmethod
    def sync_liabilities(db: Session, item_id: UUID, access_token: str) -> int:
        """Sync credit card statement balance and due dates from Plaid Liabilities API.
        No-op if Item was not linked with liabilities product."""
        from app.plaid_client import plaid_client
        
        try:
            data = plaid_client.get_liabilities(access_token)
        except Exception as e:
            error_msg = str(e).upper()
            if 'PRODUCT_NOT_READY' in error_msg or 'PRODUCTS_NOT_READY' in error_msg or 'NOT_ENABLED' in error_msg or 'ADDITIONAL_CONSENT_REQUIRED' in error_msg:
                return 0
            raise
        
        credit_list = data.get('credit') or []
        existing_accounts = db.query(Account).filter(
            Account.item_id == item_id,
            Account.is_active == True
        ).all()
        account_by_provider_id = {acc.provider_account_id: acc for acc in existing_accounts}
        
        count = 0
        for cc in credit_list:
            provider_id = cc.get('account_id')
            if not provider_id or provider_id not in account_by_provider_id:
                continue
            account = account_by_provider_id[provider_id]
            lsb = cc.get('last_statement_balance')
            lsid = cc.get('last_statement_issue_date')
            npdd = cc.get('next_payment_due_date')
            mpa = cc.get('minimum_payment_amount')
            lpa = cc.get('last_payment_amount')
            lpd = cc.get('last_payment_date')
            is_overdue = cc.get('is_overdue')
            
            def parse_date(v):
                if v is None:
                    return None
                if isinstance(v, date):
                    return v
                if isinstance(v, datetime):
                    return v.date()
                if isinstance(v, str):
                    try:
                        return datetime.strptime(v[:10], '%Y-%m-%d').date()
                    except Exception:
                        return None
                return None
            
            liability = db.query(AccountLiability).filter(AccountLiability.account_pk == account.id).first()
            if liability is None:
                liability = AccountLiability(account_pk=account.id)
                db.add(liability)
            liability.last_statement_balance = Decimal(str(lsb)) if lsb is not None else None
            liability.last_statement_issue_date = parse_date(lsid)
            liability.next_payment_due_date = parse_date(npdd)
            liability.minimum_payment_amount = Decimal(str(mpa)) if mpa is not None else None
            liability.last_payment_amount = Decimal(str(lpa)) if lpa is not None else None
            liability.last_payment_date = parse_date(lpd)
            liability.is_overdue = is_overdue
            liability.as_of = datetime.utcnow()
            count += 1
        
        return count

    @staticmethod
    def _upsert_transaction_page(db: Session, account_map: Dict[str, UUID], transactions: List[Any]) -> int:
        """Store one page of Plaid transactions. Skips rows for other accounts."""

        def store_one(txn_data: Any) -> bool:
            account_id = txn_data.get('account_id')
            if account_id not in account_map:
                return False
            parsed = TransactionSyncService.parse_transaction(txn_data, db)
            TransactionSyncService.upsert_transaction(db, account_map[account_id], parsed)
            return True

        try:
            added = 0
            for txn_data in transactions:
                if store_one(txn_data):
                    added += 1
            db.commit()
            return added
        except Exception as e:
            error_str = str(e)
            db.rollback()
            if 'UniqueViolation' not in error_str and 'duplicate key' not in error_str.lower():
                raise
            added = 0
            for txn_data in transactions:
                try:
                    if store_one(txn_data):
                        db.commit()
                        added += 1
                except Exception as one_error:
                    db.rollback()
                    one_error_str = str(one_error)
                    if 'UniqueViolation' in one_error_str or 'duplicate key' in one_error_str.lower():
                        continue
                    raise
            return added

    @staticmethod
    def backfill_account_transactions(
        db: Session,
        item_id: UUID,
        provider_account_ids: List[str],
        backfill_days: int = 90,
    ) -> Dict[str, Any]:
        """Download history for accounts just added to an existing connection.

        Uses /transactions/get for those Plaid account ids only. The Item cursor
        is not read or updated, so the other accounts stay on incremental sync.
        """
        start_time = datetime.utcnow()
        provider_account_ids = [account_id for account_id in provider_account_ids if account_id]
        if not provider_account_ids:
            return {'added': 0, 'accounts': 0, 'backfill_days': backfill_days}

        item = db.query(Item).filter(Item.id == item_id).first()
        if not item:
            raise ValueError(f"Item {item_id} not found")

        accounts = db.query(Account).filter(
            Account.item_id == item_id,
            Account.provider_account_id.in_(provider_account_ids),
            Account.is_active == True,
        ).all()
        account_map = {account.provider_account_id: account.id for account in accounts}
        if not account_map:
            return {'added': 0, 'accounts': 0, 'backfill_days': backfill_days}

        access_token = encryption.decrypt(item.access_token_enc, item.user_id)
        window_days = min(730, backfill_days)
        end_date = date.today()
        start_date = end_date - timedelta(days=window_days)

        added_count = 0
        offset = 0
        total_fetched = 0
        total_transactions = 0

        while True:
            transactions_response = plaid_client.get_transactions(
                access_token,
                start_date,
                end_date,
                options={
                    'account_ids': list(account_map.keys()),
                    'count': 100,
                    'offset': offset,
                },
            )
            transactions = transactions_response.get('transactions', []) or []
            if total_transactions == 0:
                total_transactions = transactions_response.get('total_transactions', 0) or 0
            if not transactions:
                break

            added_count += TransactionSyncService._upsert_transaction_page(
                db, account_map, transactions
            )
            total_fetched += len(transactions)
            if total_fetched >= total_transactions or len(transactions) < 100:
                break
            offset += len(transactions)

        item = db.query(Item).filter(Item.id == item_id).first()
        db.add(EventLog(
            user_id=item.user_id,
            item_id=item.id,
            event='account_history_backfill',
            payload={
                'accounts': len(account_map),
                'masks': [account.mask for account in accounts],
                'added': added_count,
                'backfill_days': window_days,
                'duration_ms': int((datetime.utcnow() - start_time).total_seconds() * 1000),
            },
        ))
        db.commit()

        return {
            'added': added_count,
            'accounts': len(account_map),
            'backfill_days': window_days,
        }
    
    @staticmethod
    def sync_transactions(
        db: Session,
        item_id: UUID,
        backfill_days: int = 90
    ) -> Dict[str, Any]:
        """
        Sync transactions for an Item.
        Uses /transactions/sync with cursor.
        """
        start_time = datetime.utcnow()
        
        # Get Item
        item = db.query(Item).filter(Item.id == item_id).first()
        if not item:
            raise ValueError(f"Item {item_id} not found")
        
        # Decrypt access token
        access_token = encryption.decrypt(item.access_token_enc, item.user_id)
        
        # Get user to check tier (for logging only - we store all data now)
        user = db.query(User).filter(User.id == item.user_id).first()
        
        # NOTE: We now store ALL transactions regardless of tier
        # Filtering is done at API level (see list_transactions endpoint)
        # This allows users to upgrade and immediately access full history
        
        # Get accounts for this item
        accounts = db.query(Account).filter(
            Account.item_id == item_id,
            Account.is_active == True
        ).all()
        
        account_map = {acc.provider_account_id: acc.id for acc in accounts}

        # Accounts Plaid no longer returns, such as a replaced card, keep their history.
        live_accounts_known = True
        try:
            live_provider_ids = {
                acc.get('account_id')
                for acc in plaid_client.get_accounts(access_token).get('accounts', [])
            }
        except Exception as e:
            print(f"Warning: Could not list live accounts before sync: {e}")
            live_provider_ids = set(account_map.keys())
            live_accounts_known = False
        preserved_account_ids = {
            account_id for provider_id, account_id in account_map.items()
            if provider_id not in live_provider_ids
        }
        if live_accounts_known:
            note_missing_accounts(db, accounts, live_provider_ids)
        
        added_count = 0
        modified_count = 0
        removed_count = 0
        
        cursor = item.cursor
        
        # For new items (cursor=None), try /transactions/get first for full historical sync
        # If PRODUCT_NOT_READY, fall back to /transactions/sync
        # Since we request 730 days in Link token, we should be able to get full history
        if cursor is None and backfill_days > 90:
            # Try /transactions/get for full historical sync (up to 730 days)
            # This works once Plaid has processed the item
            # Note: /transactions/get is paginated (100 per page), so we need to loop
            try:
                end_date = date.today()
                start_date = end_date - timedelta(days=min(730, backfill_days))
                
                # Fetch all pages of transactions, processing and committing in batches
                # This allows users to see progress as transactions appear incrementally
                offset = 0
                total_fetched = 0
                total_transactions = 0
                
                while True:
                    transactions_response = plaid_client.get_transactions(
                        access_token, start_date, end_date, options={'count': 100, 'offset': offset}
                    )
                    transactions = transactions_response.get('transactions', [])
                    if total_transactions == 0:
                        total_transactions = transactions_response.get('total_transactions', 0)
                    
                    if not transactions:
                        break
                    
                    # Process transactions from this page immediately
                    page_added = 0
                    for txn_data in transactions:
                        account_id = txn_data.get('account_id')
                        if account_id in account_map:
                            try:
                                parsed = TransactionSyncService.parse_transaction(txn_data, db)
                                TransactionSyncService.upsert_transaction(
                                    db, account_map[account_id], parsed
                                )
                                page_added += 1
                            except Exception as e:
                                # Handle duplicate key errors gracefully (transaction already exists)
                                error_str = str(e)
                                if 'UniqueViolation' in error_str or 'duplicate key' in error_str.lower():
                                    # Transaction already exists, skip it
                                    db.rollback()
                                    continue
                                else:
                                    # Other error, rollback and re-raise
                                    db.rollback()
                                    raise
                    
                    # Commit after each page so transactions appear in the app immediately
                    try:
                        db.commit()
                        added_count += page_added
                    except Exception as e:
                        # Handle commit errors (e.g., duplicates in batch)
                        error_str = str(e)
                        if 'UniqueViolation' in error_str or 'duplicate key' in error_str.lower():
                            db.rollback()
                            # Try processing one by one to skip duplicates
                            for txn_data in transactions:
                                account_id = txn_data.get('account_id')
                                if account_id in account_map:
                                    try:
                                        parsed = TransactionSyncService.parse_transaction(txn_data, db)
                                        TransactionSyncService.upsert_transaction(
                                            db, account_map[account_id], parsed
                                        )
                                        db.commit()
                                        added_count += 1
                                    except Exception as e2:
                                        error_str2 = str(e2)
                                        if 'UniqueViolation' in error_str2 or 'duplicate key' in error_str2.lower():
                                            db.rollback()
                                            continue
                                        else:
                                            db.rollback()
                                            raise
                        else:
                            db.rollback()
                            raise
                    total_fetched += len(transactions)
                    
                    # If we've fetched all transactions, break
                    if total_fetched >= total_transactions or len(transactions) < 100:
                        break
                    
                    offset += len(transactions)
                
                # After fetching full history, initialize cursor for future incremental syncs
                try:
                    sync_response = plaid_client.sync_transactions(access_token, None)
                    cursor = sync_response['next_cursor']
                except Exception as e:
                    print(f"Warning: Could not initialize sync cursor after full sync: {e}")
                    cursor = None
                has_more = False
            except Exception as e:
                # If PRODUCT_NOT_READY or other error, fall back to /transactions/sync
                # This happens when the item was just created and isn't ready yet
                error_msg = str(e)
                if 'PRODUCT_NOT_READY' in error_msg:
                    print(f"Item not ready yet, using /transactions/sync instead: {e}")
                    # For new items that aren't ready, /transactions/sync with cursor=None
                    # typically only returns recent transactions (14-30 days)
                    # For Pro users expecting 2-year history, we'll need to retry /transactions/get later
                    # For now, use /transactions/sync to at least get some data
                else:
                    print(f"Error using /transactions/get, falling back to /transactions/sync: {e}")
                # Fall through to /transactions/sync logic below
                cursor = None
                has_more = True
        else:
            has_more = True
        
        # Use /transactions/sync for incremental syncs or as fallback
        while has_more:
            response = plaid_client.sync_transactions(access_token, cursor)
            
            # Process added
            for txn_data in response['added']:
                account_id = txn_data['account_id']
                if account_id in account_map:
                    parsed = TransactionSyncService.parse_transaction(txn_data, db)
                    # Store ALL transactions (filtering done at API level based on tier)
                    TransactionSyncService.upsert_transaction(
                        db, account_map[account_id], parsed
                    )
                    added_count += 1
            
            # Process modified
            for txn_data in response['modified']:
                account_id = txn_data['account_id']
                if account_id in account_map:
                    parsed = TransactionSyncService.parse_transaction(txn_data, db)
                    TransactionSyncService.upsert_transaction(
                        db, account_map[account_id], parsed
                    )
                    modified_count += 1
            
            # Process removed
            for removed_data in response['removed']:
                txn_id = removed_data['transaction_id']
                # Find which account this belongs to (need to check all).
                # Skip accounts Plaid dropped so a replaced card keeps its history.
                for account_pk in account_map.values():
                    if account_pk in preserved_account_ids:
                        continue
                    TransactionSyncService.mark_removed(db, account_pk, txn_id)
                removed_count += 1
            
            cursor = response['next_cursor']
            has_more = response['has_more']
        
        # Sync account balances
        balance_count = TransactionSyncService.sync_account_balances(db, item_id, access_token)
        # Sync credit card statement/due dates (liabilities); no-op if product not enabled
        try:
            liabilities_count = TransactionSyncService.sync_liabilities(db, item_id, access_token)
        except Exception as e:
            print(f"Warning: Failed to sync liabilities: {e}")
            liabilities_count = 0
        
        # NOTE: We no longer delete old transactions for Basic/Plus users
        # All transactions are stored, filtering is done at API level
        
        # Update Item cursor
        item.cursor = cursor
        item.last_sync_at = datetime.utcnow()
        
        # Log event
        event = EventLog(
            user_id=item.user_id,
            item_id=item.id,
            event='transaction_sync',
            payload={
                'added': added_count,
                'modified': modified_count,
                'removed': removed_count,
                'balances_synced': balance_count,
                'liabilities_synced': liabilities_count,
                'duration_ms': int((datetime.utcnow() - start_time).total_seconds() * 1000)
            }
        )
        db.add(event)
        db.commit()
        
        return {
            'item_id': item_id,
            'added': added_count,
            'modified': modified_count,
            'removed': removed_count,
            'balances_synced': balance_count,
            'liabilities_synced': liabilities_count,
            'duration_ms': int((datetime.utcnow() - start_time).total_seconds() * 1000)
        }


transaction_sync_service = TransactionSyncService()

