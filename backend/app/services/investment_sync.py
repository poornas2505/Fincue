"""Investment sync service."""
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from uuid import UUID
from datetime import datetime, date
from decimal import Decimal

from app.models import Item, Account, Holding, InvestmentTransaction, EventLog
from app.plaid_client import plaid_client
from app.security import encryption


class InvestmentSyncService:
    """Handle investment synchronization."""
    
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
            return InvestmentSyncService.make_json_serializable(dict_obj)
        elif hasattr(obj, '__dict__'):
            # It's a regular object - convert to dict
            return {k: InvestmentSyncService.make_json_serializable(v) 
                    for k, v in obj.__dict__.items() if not k.startswith('_')}
        elif isinstance(obj, dict):
            return {k: InvestmentSyncService.make_json_serializable(v) 
                    for k, v in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [InvestmentSyncService.make_json_serializable(item) for item in obj]
        elif obj is None or isinstance(obj, (str, int, float, bool)):
            return obj
        else:
            # Fallback: convert to string
            return str(obj)
    
    @staticmethod
    def upsert_holding(
        db: Session,
        account_pk: UUID,
        holding_data: Dict[str, Any],
        as_of: date
    ) -> Holding:
        """Upsert holding - update existing or create new."""
        symbol = holding_data.get('symbol')
        
        # Check if holding already exists for this account and symbol
        existing_holding = db.query(Holding).filter(
            Holding.account_pk == account_pk,
            Holding.symbol == symbol
        ).first()
        
        if existing_holding:
            # Update existing holding
            existing_holding.as_of = as_of
            existing_holding.asset_class = holding_data.get('asset_class')
            existing_holding.quantity = Decimal(str(holding_data['quantity'])) if holding_data.get('quantity') else None
            existing_holding.price = Decimal(str(holding_data['price'])) if holding_data.get('price') else None
            existing_holding.value = Decimal(str(holding_data['value'])) if holding_data.get('value') else None
            existing_holding.cost_basis = Decimal(str(holding_data['cost_basis'])) if holding_data.get('cost_basis') else None
            existing_holding.raw_json = InvestmentSyncService.make_json_serializable(holding_data)
            return existing_holding
        else:
            # Create new holding
            holding = Holding(
                account_pk=account_pk,
                as_of=as_of,
                symbol=symbol,
                asset_class=holding_data.get('asset_class'),
                quantity=Decimal(str(holding_data['quantity'])) if holding_data.get('quantity') else None,
                price=Decimal(str(holding_data['price'])) if holding_data.get('price') else None,
                value=Decimal(str(holding_data['value'])) if holding_data.get('value') else None,
                cost_basis=Decimal(str(holding_data['cost_basis'])) if holding_data.get('cost_basis') else None,
                raw_json=InvestmentSyncService.make_json_serializable(holding_data)
            )
            db.add(holding)
            return holding
    
    @staticmethod
    def upsert_investment_transaction(
        db: Session,
        account_pk: UUID,
        inv_txn_data: Dict[str, Any]
    ) -> InvestmentTransaction:
        """Upsert investment transaction."""
        # Check if already exists by provider ID if available
        provider_id = inv_txn_data.get('investment_transaction_id')
        
        if provider_id:
            existing = db.query(InvestmentTransaction).filter(
                InvestmentTransaction.account_pk == account_pk,
                InvestmentTransaction.provider_investment_transaction_id == provider_id
            ).first()
            
            if existing:
                return existing
        
        # Parse dates - handle both string and date objects
        trade_date_val = inv_txn_data.get('date')
        if trade_date_val:
            if isinstance(trade_date_val, str):
                trade_date = datetime.fromisoformat(trade_date_val).date()
            elif isinstance(trade_date_val, date):
                trade_date = trade_date_val
            elif isinstance(trade_date_val, datetime):
                trade_date = trade_date_val.date()
            else:
                trade_date = None
        else:
            trade_date = None
        
        settle_date_val = inv_txn_data.get('settle_date')
        if settle_date_val:
            if isinstance(settle_date_val, str):
                settle_date = datetime.fromisoformat(settle_date_val).date()
            elif isinstance(settle_date_val, date):
                settle_date = settle_date_val
            elif isinstance(settle_date_val, datetime):
                settle_date = settle_date_val.date()
            else:
                settle_date = None
        else:
            settle_date = None
        
        # Parse txn_type - handle both string and enum objects
        txn_type_val = inv_txn_data.get('type')
        if txn_type_val:
            txn_type = str(txn_type_val) if not isinstance(txn_type_val, str) else txn_type_val
        else:
            txn_type = None
        
        # Create new
        inv_txn = InvestmentTransaction(
            account_pk=account_pk,
            provider_investment_transaction_id=provider_id,
            symbol=inv_txn_data.get('security', {}).get('ticker_symbol') if inv_txn_data.get('security') else None,
            txn_type=txn_type,
            trade_date=trade_date,
            settle_date=settle_date,
            quantity=Decimal(str(inv_txn_data['quantity'])) if inv_txn_data.get('quantity') else None,
            price=Decimal(str(inv_txn_data['price'])) if inv_txn_data.get('price') else None,
            amount=Decimal(str(inv_txn_data['amount'])) if inv_txn_data.get('amount') else None,
            fees=Decimal(str(inv_txn_data['fees'])) if inv_txn_data.get('fees') else None,
            raw_json=InvestmentSyncService.make_json_serializable(inv_txn_data)
        )
        db.add(inv_txn)
        return inv_txn
    
    @staticmethod
    def sync_investments(
        db: Session,
        item_id: UUID,
        force_refresh: bool = False
    ) -> Dict[str, Any]:
        """
        Sync investment holdings and transactions.
        """
        start_time = datetime.utcnow()
        
        # Get Item
        item = db.query(Item).filter(Item.id == item_id).first()
        if not item:
            raise ValueError(f"Item {item_id} not found")
        
        # Decrypt access token
        access_token = encryption.decrypt(item.access_token_enc, item.user_id)
        
        # Get accounts for this item
        accounts = db.query(Account).filter(
            Account.item_id == item_id,
            Account.is_active == True
        ).all()
        
        account_map = {acc.provider_account_id: acc.id for acc in accounts}
        
        holdings_count = 0
        inv_txns_count = 0
        
        # Get holdings
        # Try to get holdings - this will fail for non-investment accounts (e.g., credit cards)
        # which is expected and should be handled gracefully
        try:
            holdings_response = plaid_client.get_holdings(access_token)
        except Exception as e:
            # If holdings call fails (e.g., for credit cards), that's okay - just skip investment sync
            # Log the error but don't fail the entire sync
            print(f"Holdings not available for item {item_id} (likely non-investment account): {e}")
            holdings_response = {'accounts': [], 'holdings': [], 'securities': []}
        as_of = date.today()
        
        for holding_data in holdings_response.get('holdings', []):
            account_id = holding_data['account_id']
            if account_id in account_map:
                # Merge security data
                security_id = holding_data.get('security_id')
                security = next(
                    (s for s in holdings_response.get('securities', []) if s.get('security_id') == security_id),
                    None
                )
                
                holding_info = {
                    'symbol': security.get('ticker_symbol') if security else None,
                    'asset_class': holding_data.get('type'),
                    'quantity': holding_data.get('quantity'),
                    'price': holding_data.get('institution_price'),
                    'value': holding_data.get('institution_value'),
                    'cost_basis': holding_data.get('cost_basis'),
                }
                
                InvestmentSyncService.upsert_holding(
                    db, account_map[account_id], holding_info, as_of
                )
                holdings_count += 1
        
        # Get investment transactions (last 90 days)
        from datetime import timedelta
        end_date = date.today()
        start_date = end_date - timedelta(days=90)
        
        # Try to get investment transactions - this will fail for non-investment accounts
        try:
            inv_txns_response = plaid_client.get_investment_transactions(
                access_token, start_date, end_date
            )
        except Exception as e:
            # If investment transactions call fails (e.g., for credit cards), that's okay
            print(f"Investment transactions not available for item {item_id} (likely non-investment account): {e}")
            inv_txns_response = {'investment_transactions': [], 'securities': [], 'accounts': []}
        
        for inv_txn_data in inv_txns_response.get('investment_transactions', []):
            account_id = inv_txn_data['account_id']
            if account_id in account_map:
                # Merge security data
                security_id = inv_txn_data.get('security_id')
                security = next(
                    (s for s in inv_txns_response.get('securities', []) if s.get('security_id') == security_id),
                    None
                )
                
                if security:
                    inv_txn_data['security'] = security
                
                InvestmentSyncService.upsert_investment_transaction(
                    db, account_map[account_id], inv_txn_data
                )
                inv_txns_count += 1
        
        # Update Item
        item.last_sync_at = datetime.utcnow()
        
        # Log event
        event = EventLog(
            user_id=item.user_id,
            item_id=item.id,
            event='investment_sync',
            payload={
                'holdings': holdings_count,
                'inv_txns': inv_txns_count,
                'duration_ms': int((datetime.utcnow() - start_time).total_seconds() * 1000)
            }
        )
        db.add(event)
        db.commit()
        
        return {
            'item_id': item_id,
            'holdings': holdings_count,
            'inv_txns': inv_txns_count,
            'duration_ms': int((datetime.utcnow() - start_time).total_seconds() * 1000)
        }


investment_sync_service = InvestmentSyncService()

