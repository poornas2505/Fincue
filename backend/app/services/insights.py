"""Insights calculation service."""
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, desc
from uuid import UUID
from datetime import datetime, date, timedelta
from decimal import Decimal

from app.models import Account, AccountLiability, Transaction, Balance, Holding, Property, Item


class InsightsService:
    """Calculate financial insights."""
    
    @staticmethod
    def calculate_cashflow(
        db: Session,
        user_id: UUID,
        days: int = 30
    ) -> Dict[str, Any]:
        """Calculate cashflow for a period."""
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        # Get transactions for user's accounts
        transactions = db.query(Transaction).join(Account).filter(
            Account.item_id.in_(
                db.query(Account.item_id).join(Account.item).filter(
                    Account.item.has(user_id=user_id)
                )
            ),
            Account.is_active == True,
            Transaction.posted_at >= start_date,
            Transaction.posted_at <= end_date,
            Transaction.is_removed == False,
            Transaction.is_pending == False
        ).all()
        
        income = Decimal('0')
        expenses = Decimal('0')
        
        for txn in transactions:
            # Skip transactions with "Payment" in merchant name (credit card payments, etc.)
            merchant = (txn.merchant or '').lower()
            merchant_normalized = (txn.merchant_normalized or '').lower()
            if 'payment' in merchant or 'payment' in merchant_normalized:
                continue
            
            # For credit cards: positive amounts are refunds (reduce expenses)
            # For checking: positive amounts could be income (salary, deposits)
            account_type = txn.account.type if hasattr(txn, 'account') else None
            
            if txn.amount > 0:
                # Positive amount
                if account_type == 'credit':
                    # It's a refund on a credit card - reduce expenses
                    expenses -= txn.amount
                else:
                    # It's income (salary, deposit, etc.)
                    income += txn.amount
            else:
                # Negative amount - expense
                expenses += abs(txn.amount)
        
        return {
            'period_days': days,
            'income': income,
            'expenses': expenses,
            'net': income - expenses
        }
    
    @staticmethod
    def calculate_total_cash(db: Session, user_id: UUID) -> Decimal:
        """Calculate total cash across all accounts (excluding credit cards)."""
        # Get latest balance for each account
        subquery = db.query(
            Balance.account_pk,
            func.max(Balance.as_of).label('latest_as_of')
        ).group_by(Balance.account_pk).subquery()
        
        # Only include depository accounts (checking, savings, etc.)
        # Exclude credit cards since they're liabilities
        total = db.query(func.sum(Balance.current)).join(
            subquery,
            and_(
                Balance.account_pk == subquery.c.account_pk,
                Balance.as_of == subquery.c.latest_as_of
            )
        ).join(Account).filter(
            Account.item_id.in_(
                db.query(Account.item_id).join(Account.item).filter(
                    Account.item.has(user_id=user_id)
                )
            ),
            Account.is_active == True,
            Account.type == 'depository'  # Only depository, not credit
        ).scalar()
        
        return total or Decimal('0')
    
    @staticmethod
    def calculate_total_investments(db: Session, user_id: UUID) -> Decimal:
        """Calculate total investment value."""
        # Get latest holdings for each account
        subquery = db.query(
            Holding.account_pk,
            func.max(Holding.as_of).label('latest_as_of')
        ).group_by(Holding.account_pk).subquery()
        
        total = db.query(func.sum(Holding.value)).join(
            subquery,
            and_(
                Holding.account_pk == subquery.c.account_pk,
                Holding.as_of == subquery.c.latest_as_of
            )
        ).join(Account).filter(
            Account.item_id.in_(
                db.query(Account.item_id).join(Account.item).filter(
                    Account.item.has(user_id=user_id)
                )
            ),
            Account.is_active == True
        ).scalar()
        
        return total or Decimal('0')
    
    @staticmethod
    def calculate_runway(
        db: Session,
        user_id: UUID,
        liquid_balance: Decimal,
        avg_monthly_net: Decimal
    ) -> float | None:
        """Calculate runway in months."""
        if avg_monthly_net >= 0:
            return None  # Positive cash flow, infinite runway
        
        if liquid_balance <= 0:
            return 0.0
        
        monthly_burn = abs(avg_monthly_net)
        if monthly_burn == 0:
            return None
        
        return float(liquid_balance / monthly_burn)
    
    @staticmethod
    def calculate_top_categories(
        db: Session,
        user_id: UUID,
        days: int = 30,
        limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Get top spending categories."""
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        results = db.query(
            Transaction.category,
            func.sum(func.abs(Transaction.amount)).label('total_amount'),
            func.count(Transaction.id).label('txn_count')
        ).join(Account).filter(
            Account.item_id.in_(
                db.query(Account.item_id).join(Account.item).filter(
                    Account.item.has(user_id=user_id)
                )
            ),
            Account.is_active == True,
            Transaction.posted_at >= start_date,
            Transaction.posted_at <= end_date,
            Transaction.is_removed == False,
            Transaction.is_pending == False,
            Transaction.amount < 0,  # Only expenses
            Transaction.category.isnot(None)
        ).group_by(Transaction.category).order_by(
            func.sum(func.abs(Transaction.amount)).desc()
        ).limit(limit).all()
        
        return [
            {
                'category': r.category,
                'amount': r.total_amount,
                'transaction_count': r.txn_count
            }
            for r in results
        ]
    
    @staticmethod
    def calculate_top_merchants(
        db: Session,
        user_id: UUID,
        days: int = 30,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Get top merchants by spending."""
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        results = db.query(
            Transaction.merchant_normalized,
            func.sum(func.abs(Transaction.amount)).label('total_amount'),
            func.count(Transaction.id).label('txn_count')
        ).join(Account).filter(
            Account.item_id.in_(
                db.query(Account.item_id).join(Account.item).filter(
                    Account.item.has(user_id=user_id)
                )
            ),
            Account.is_active == True,
            Transaction.posted_at >= start_date,
            Transaction.posted_at <= end_date,
            Transaction.is_removed == False,
            Transaction.is_pending == False,
            Transaction.amount < 0,  # Only expenses
            Transaction.merchant_normalized.isnot(None)
        ).group_by(Transaction.merchant_normalized).order_by(
            func.sum(func.abs(Transaction.amount)).desc()
        ).limit(limit).all()
        
        return [
            {
                'merchant': r.merchant_normalized,
                'amount': r.total_amount,
                'transaction_count': r.txn_count
            }
            for r in results
        ]
    
    @staticmethod
    def calculate_property_equity(db: Session, user_id: UUID) -> Dict[str, Any]:
        """Calculate total property equity for user."""
        try:
            properties = db.query(Property).filter(Property.user_id == user_id).all()
            
            total_equity = 0.0
            total_property_value = 0.0
            total_mortgage_balance = 0.0
            property_details = []
            
            for property in properties:
                if not property.current_value:
                    continue
                    
                # Calculate mortgage balance (from linked account or manual)
                mortgage_balance = 0.0
                if property.mortgage_account_id:
                    # Get balance from linked mortgage account
                    mortgage_account = db.query(Account).filter(
                        Account.id == property.mortgage_account_id,
                        Account.item.has(user_id=user_id)
                    ).first()
                    if mortgage_account:
                        # Get the latest balance for this account
                        latest_balance = db.query(Balance).filter(
                            Balance.account_pk == mortgage_account.id
                        ).order_by(desc(Balance.as_of)).first()
                        
                        if latest_balance:
                            # For mortgage accounts, the balance is typically negative (debt)
                            # We want the positive amount owed
                            mortgage_balance = abs(float(latest_balance.current or 0))
                elif property.mortgage_balance:
                    mortgage_balance = float(property.mortgage_balance)
                
                # Calculate equity (property value - mortgage balance)
                property_value = float(property.current_value)
                equity = property_value - mortgage_balance
                
                total_equity += equity
                total_property_value += property_value
                total_mortgage_balance += mortgage_balance
                
                property_details.append({
                    'address': property.address,
                    'current_value': property_value,
                    'mortgage_balance': mortgage_balance,
                    'equity': equity
                })
            
            return {
                'total_equity': total_equity,
                'total_property_value': total_property_value,
                'total_mortgage_balance': total_mortgage_balance,
                'property_count': len(properties),
                'properties': property_details
            }
        except Exception as e:
            # Return zero values if there's an error
            return {
                'total_equity': 0.0,
                'total_property_value': 0.0,
                'total_mortgage_balance': 0.0,
                'property_count': 0,
                'properties': []
            }
    
    @staticmethod
    def get_overview(db: Session, user_id: UUID) -> Dict[str, Any]:
        """Get complete overview for dashboard."""
        total_cash = InsightsService.calculate_total_cash(db, user_id)
        total_investments = InsightsService.calculate_total_investments(db, user_id)
        property_equity = InsightsService.calculate_property_equity(db, user_id)
        
        cashflow_30d = InsightsService.calculate_cashflow(db, user_id, 30)
        cashflow_90d = InsightsService.calculate_cashflow(db, user_id, 90)
        
        avg_monthly_net = cashflow_90d['net'] / 3  # 90 days / 3 months
        runway_months = InsightsService.calculate_runway(
            db, user_id, total_cash, avg_monthly_net
        )
        
        # Calculate insights
        top_categories = InsightsService.calculate_top_categories(db, user_id, days=30, limit=5)
        top_merchants = InsightsService.calculate_top_merchants(db, user_id, days=30, limit=5)
        
        upcoming_payments = InsightsService.get_upcoming_payments(db, user_id, days=7)

        return {
            'total_cash': total_cash,
            'total_investments': total_investments,
            'property_equity': property_equity,
            'cashflow_30d': cashflow_30d,
            'cashflow_90d': cashflow_90d,
            'runway_months': runway_months,
            'unrealized_pl': None,  # TODO: implement P/L calc
            'top_categories': top_categories,
            'top_merchants': top_merchants,
            'upcoming_payments': upcoming_payments,
        }

    @staticmethod
    def get_upcoming_payments(db: Session, user_id: UUID, days: int = 7) -> List[Dict[str, Any]]:
        """Return liabilities with a next_payment_due_date within `days` from today."""
        today = date.today()
        cutoff = today + timedelta(days=days)

        rows = (
            db.query(AccountLiability, Account)
            .join(Account, AccountLiability.account_pk == Account.id)
            .join(Item, Account.item_id == Item.id)
            .filter(
                Item.user_id == user_id,
                Account.is_active == True,
                AccountLiability.next_payment_due_date != None,
                AccountLiability.next_payment_due_date >= today,
                AccountLiability.next_payment_due_date <= cutoff,
            )
            .order_by(AccountLiability.next_payment_due_date)
            .all()
        )

        result: List[Dict[str, Any]] = []
        for liab, acct in rows:
            result.append({
                'account_name': acct.name,
                'account_type': acct.type,
                'account_subtype': acct.subtype,
                'mask': acct.mask,
                'institution_id': acct.institution_id,
                'next_payment_due_date': liab.next_payment_due_date.isoformat() if liab.next_payment_due_date else None,
                'minimum_payment_amount': float(liab.minimum_payment_amount) if liab.minimum_payment_amount else None,
                'statement_balance': float(liab.last_statement_balance) if liab.last_statement_balance else None,
                'is_overdue': liab.is_overdue,
            })

        return result

    @staticmethod
    def get_monthly_balances(
        db: Session,
        user_id: UUID,
        months: int = 12
    ) -> List[Dict[str, Any]]:
        """Get monthly balance trends using SQL aggregation."""
        from dateutil.relativedelta import relativedelta
        
        end_date = datetime.utcnow().date()
        # For "last N months", we want exactly N calendar months including the current month
        # Example: If today is Jan 15 and months=3, we want Nov, Dec, Jan (3 months)
        # Start from the 1st of the month that is (months-1) months ago
        start_date = (end_date - relativedelta(months=months-1)).replace(day=1)
        
        # Use Python-based aggregation (reliable, works always)
        # TODO: Optimize with SQL aggregation once we verify the syntax works
        # Get all balances for user's accounts
        balances = db.query(Balance).join(Account).join(Account.item).filter(
            Account.item.has(user_id=user_id),
            Account.is_active == True,
            Balance.as_of >= start_date,
            Balance.as_of <= end_date
        ).order_by(Balance.as_of).all()
        
        # Group by month
        monthly_data = {}
        for bal in balances:
            month_key = bal.as_of.strftime('%Y-%m')
            if month_key not in monthly_data:
                monthly_data[month_key] = Decimal('0')
            monthly_data[month_key] += (bal.current or Decimal('0'))
        
        return [
            {'month': month, 'balance': balance}
            for month, balance in sorted(monthly_data.items())
        ]
    
    @staticmethod
    def get_monthly_expenses(
        db: Session,
        user_id: UUID,
        months: int = 12
    ) -> List[Dict[str, Any]]:
        """Get monthly expense trends for all categories using SQL aggregation."""
        from dateutil.relativedelta import relativedelta
        import logging
        
        logger = logging.getLogger(__name__)
        
        end_date = datetime.utcnow().date()
        # For "last N months", we want exactly N calendar months including the current month
        # Example: If today is Jan 15 and months=3, we want Nov, Dec, Jan (3 months)
        # Start from the 1st of the month that is (months-1) months ago
        start_date = (end_date - relativedelta(months=months-1)).replace(day=1)
        
        # Use Python-based aggregation (reliable, works always)
        # TODO: Optimize with SQL aggregation once we verify the syntax works
        import time
        start_time = time.time()
        
        # Get all expense transactions (negative amounts)
        transactions = db.query(Transaction).join(Account).join(Account.item).filter(
            Account.item.has(user_id=user_id),
            Account.is_active == True,
            Transaction.posted_at >= datetime.combine(start_date, datetime.min.time()),
            Transaction.posted_at <= datetime.combine(end_date, datetime.max.time()),
            Transaction.is_removed == False,
            Transaction.is_pending == False,
            Transaction.amount < 0  # Only expenses
        ).all()
        
        query_time = time.time() - start_time
        logger.info(f"Loaded {len(transactions)} transactions in {query_time:.2f}s")
        
        # Get all unique categories across all months
        all_categories = sorted(set(txn.category or 'Uncategorized' for txn in transactions))
        
        # Group by month and category
        monthly_data = {}
        for txn in transactions:
            if not txn.posted_at:
                continue
            month_key = txn.posted_at.strftime('%Y-%m')
            category = txn.category or 'Uncategorized'
            
            if month_key not in monthly_data:
                monthly_data[month_key] = {}
            
            if category not in monthly_data[month_key]:
                monthly_data[month_key][category] = Decimal('0')
            monthly_data[month_key][category] += abs(txn.amount)
        
        # Convert to list format - include all categories (complete matrix)
        result = []
        for month in sorted(monthly_data.keys()):
            categories = monthly_data[month]
            month_data = {'month': month}
            
            # Include all categories (even if 0 for that month)
            for category in all_categories:
                month_data[category] = categories.get(category, Decimal('0'))
            
            result.append(month_data)
        
        process_time = time.time() - start_time
        logger.info(f"get_monthly_expenses completed in {process_time:.2f}s (query: {query_time:.2f}s, processing: {process_time - query_time:.2f}s)")
        
        return result
    
    @staticmethod
    def get_category_breakdown(
        db: Session,
        user_id: UUID,
        start_date: date,
        end_date: date,
        account_id: Optional[UUID] = None
    ) -> Dict[str, Any]:
        """Get expense breakdown by category with optional account filter."""
        import time
        import logging
        logger = logging.getLogger(__name__)
        start_time = time.time()
        
        # Build base filter conditions (reusable)
        base_filters = [
            Account.item.has(user_id=user_id),
            Account.is_active == True,
            Transaction.posted_at >= datetime.combine(start_date, datetime.min.time()),
            Transaction.posted_at <= datetime.combine(end_date, datetime.max.time()),
            Transaction.is_removed == False,
            Transaction.is_pending == False
        ]
        
        if account_id:
            base_filters.append(Transaction.account_pk == account_id)
        
        # Get categorized transactions (already using SQL aggregation - good!)
        categorized_query = db.query(
            Transaction.category,
            func.sum(func.abs(Transaction.amount)).label('total_amount'),
            func.count(Transaction.id).label('txn_count')
        ).join(Account).join(Account.item).filter(
            *base_filters,
            Transaction.amount < 0,  # Only expenses
            Transaction.category.isnot(None)
        ).group_by(Transaction.category).order_by(
            func.sum(func.abs(Transaction.amount)).desc()
        )
        
        categorized_results = categorized_query.all()
        categorized_time = time.time() - start_time
        
        # Get uncategorized transactions
        uncategorized_start = time.time()
        uncategorized_query = db.query(
            func.sum(func.abs(Transaction.amount)).label('total_amount'),
            func.count(Transaction.id).label('txn_count')
        ).join(Account).join(Account.item).filter(
            *base_filters,
            Transaction.amount < 0,  # Only expenses
            Transaction.category.is_(None)
        )
        
        uncategorized_result = uncategorized_query.first()
        uncategorized_time = time.time() - uncategorized_start
        
        # Calculate income for the same period
        income_start = time.time()
        income_query = db.query(
            func.sum(func.abs(Transaction.amount))
        ).join(Account).join(Account.item).filter(
            *base_filters,
            Transaction.amount > 0  # Only income
        )
        
        income_result = income_query.scalar() or Decimal('0')
        income_time = time.time() - income_start
        
        total_time = time.time() - start_time
        logger.info(f"get_category_breakdown completed in {total_time:.2f}s (categorized: {categorized_time:.2f}s, uncategorized: {uncategorized_time:.2f}s, income: {income_time:.2f}s)")
        
        # Combine results
        total_expenses = sum(r.total_amount for r in categorized_results)
        if uncategorized_result and uncategorized_result.total_amount:
            total_expenses += uncategorized_result.total_amount
        
        categories = [
            {
                'category': r.category,
                'amount': r.total_amount,
                'transaction_count': r.txn_count,
                'percentage': float(r.total_amount / total_expenses * 100) if total_expenses > 0 else 0
            }
            for r in categorized_results
        ]
        
        # Add uncategorized if exists
        if uncategorized_result and uncategorized_result.total_amount and uncategorized_result.total_amount > 0:
            categories.append({
                'category': 'Uncategorized',
                'amount': uncategorized_result.total_amount,
                'transaction_count': uncategorized_result.txn_count,
                'percentage': float(uncategorized_result.total_amount / total_expenses * 100) if total_expenses > 0 else 0
            })
        
        # Calculate income for the same period
        income_query = db.query(
            func.sum(func.abs(Transaction.amount))
        ).join(Account).join(Account.item).filter(
            *base_filters,
            Transaction.amount > 0  # Only income
        )
        
        total_income = income_query.scalar() or Decimal('0')
        
        return {
            'categories': categories,
            'total_income': total_income,
            'total_expenses': total_expenses or Decimal('0')
        }

    @staticmethod
    def get_subscriptions(
        db: Session,
        user_id: UUID,
        min_months: int = 6
    ) -> List[Dict[str, Any]]:
        """
        Detect subscriptions from recurring transactions.
        Runs from scratch on every call; only returns items that meet all criteria.
        Looks for transactions from the same merchant with similar amounts at regular intervals.
        """
        from collections import defaultdict
        from dateutil.relativedelta import relativedelta
        
        # Re-run from current transaction data (no cached list)
        # Get transactions from the last year for subscription detection
        end_date = datetime.utcnow()
        start_date = end_date - relativedelta(months=min_months)
        
        # Get all expense transactions (negative amounts); include both pending and posted
        # so we use the same "activity date" rule as the activity page (pending_at if present, else posted_at)
        activity_date = func.coalesce(Transaction.pending_at, Transaction.posted_at)
        transactions = db.query(Transaction).join(Account).join(Account.item).filter(
            Account.item.has(user_id=user_id),
            Account.is_active == True,
            activity_date >= start_date,
            activity_date <= end_date,
            Transaction.is_removed == False,
            Transaction.amount < 0,  # Only expenses
            Transaction.merchant_normalized.isnot(None),
            # Must have at least one date for activity
            (Transaction.pending_at.isnot(None)) | (Transaction.posted_at.isnot(None)),
            # Exclude loan/mortgage payments and credit card payments
            Transaction.category != 'Loan Payments',
            Transaction.category != 'Credit Card Payment',
            # Also exclude transactions from loan accounts
            Account.type != 'loan'
        ).order_by(activity_date).all()
        
        # Group transactions by merchant_normalized
        merchant_groups = defaultdict(list)
        for txn in transactions:
            merchant = txn.merchant_normalized
            if merchant:
                merchant_groups[merchant].append(txn)
        
        subscriptions = []
        now_date = datetime.utcnow().date()

        def _activity_dt(t):
            """Same rule as activity page: pending_at if present, else posted_at."""
            return t.pending_at or t.posted_at

        # Only include a merchant if it passes every criterion below; otherwise omit (remove)
        for merchant, txns in merchant_groups.items():
            if len(txns) < 3:
                continue
            
            # Sort by activity date (same as activity page: pending then posted)
            txns_sorted = sorted(txns, key=lambda t: _activity_dt(t) or datetime.min)
            
            # Calculate statistics
            amounts = [abs(float(txn.amount)) for txn in txns_sorted]
            avg_amount = sum(amounts) / len(amounts)
            median_amount = sorted(amounts)[len(amounts) // 2]
            
            # Check if amounts are similar (within 15% variance)
            variance = max(abs(amt - avg_amount) / avg_amount for amt in amounts) if avg_amount > 0 else 1.0
            if variance > 0.15:  # More than 15% variance - likely not a subscription
                continue
            
            # Calculate intervals between transactions using activity date (uniform with activity page)
            intervals = []
            for i in range(1, len(txns_sorted)):
                d1, d2 = _activity_dt(txns_sorted[i - 1]), _activity_dt(txns_sorted[i])
                if d1 and d2:
                    delta = (d2.date() if hasattr(d2, 'date') else d2) - (d1.date() if hasattr(d1, 'date') else d1)
                    intervals.append(delta.days if hasattr(delta, 'days') else 0)
            if not intervals:
                continue
            
            # Average days between charges (from consecutive transaction dates)
            avg_interval = sum(intervals) / len(intervals)
            
            # Cadence = standard name only when avg_interval falls in these day ranges; no "every N days"
            # Weekly, bi-weekly, every_4_weeks, monthly: require each interval within 1 day of average.
            # Bi-monthly and quarterly: use 40% variance + last-gap check.
            if avg_interval < 10:
                cadence = 'weekly'
            elif avg_interval < 20:
                cadence = 'bi-weekly'
            elif 26 <= avg_interval <= 29:
                cadence = 'every_4_weeks'
            elif 29 < avg_interval < 34:
                cadence = 'monthly'
            elif 48 <= avg_interval <= 72:
                cadence = 'bi-monthly'
            elif 75 <= avg_interval <= 100:
                cadence = 'quarterly'
            else:
                # Outside standard bands (e.g. 20-25, 34-54, >100) — not shown as subscription
                continue
            
            # Regularity: for weekly/monthly tier, every interval within a few days of average (allow small billing shifts)
            cadence_approximate = False
            if cadence in ('weekly', 'bi-weekly', 'every_4_weeks', 'monthly'):
                max_deviation_days = 3  # e.g. monthly ~30 ± 3 days
                if any(abs(interval - avg_interval) > max_deviation_days for interval in intervals):
                    continue
                # If not strictly within ±1 day, mark frequency as approximate
                if any(abs(interval - avg_interval) > 1 for interval in intervals):
                    cadence_approximate = True
            else:
                # Bi-monthly and above: 40% variance and no last-gap outlier
                interval_variance = max(abs(interval - avg_interval) / avg_interval for interval in intervals) if avg_interval > 0 else 1.0
                if interval_variance >= 0.4:
                    continue
                if len(intervals) >= 2:
                    last_gap = intervals[-1]
                    earlier = intervals[:-1]
                    typical_gap = sorted(earlier)[len(earlier) // 2] if earlier else last_gap
                    if typical_gap > 0 and last_gap > 1.4 * typical_gap:
                        continue
                cadence_approximate = True  # bi-monthly/quarterly use variance, not ±1 day

            # Most recent by activity date (same as activity page: pending_at if present, else posted_at)
            last_transaction = txns_sorted[-1]
            last_activity_dt = _activity_dt(last_transaction)
            last_activity_date = last_activity_dt.date() if last_activity_dt and hasattr(last_activity_dt, 'date') else (last_activity_dt if isinstance(last_activity_dt, date) else now_date)
            # Predicted next date: use cadence-based delta so monthly = +1 calendar month, every_4_weeks = +28 days, etc.
            if last_activity_dt:
                if cadence == 'weekly':
                    next_delta = relativedelta(days=7)
                elif cadence == 'bi-weekly':
                    next_delta = relativedelta(days=14)
                elif cadence == 'every_4_weeks':
                    next_delta = relativedelta(days=28)
                elif cadence == 'monthly':
                    next_delta = relativedelta(months=1)
                elif cadence == 'bi-monthly':
                    next_delta = relativedelta(months=2)
                elif cadence == 'quarterly':
                    next_delta = relativedelta(months=3)
                next_expected = last_activity_dt + next_delta
            else:
                next_expected = None
            # Only show next date if within next 4 months (so quarterly still shows)
            max_future = (datetime.utcnow() + relativedelta(months=4)).date()
            next_expected_date = next_expected.date() if next_expected and hasattr(next_expected, 'date') and next_expected.date() <= max_future else None
            
            # If it didn't repeat within expected time (interval + 50% grace), remove from list.
            # Don't show again until new charges meet subscription criteria (3+ txns, regular intervals).
            days_since_last = (now_date - last_activity_date).days if last_activity_date else 999
            expected_interval_days = (
                7 if cadence == 'weekly' else
                14 if cadence == 'bi-weekly' else
                28 if cadence == 'every_4_weeks' else
                31 if cadence == 'monthly' else
                62 if cadence == 'bi-monthly' else
                92 if cadence == 'quarterly' else 31
            )
            max_days_before_lapsed = int(expected_interval_days * 1.5)  # expected + 50% grace
            if days_since_last > max_days_before_lapsed:
                continue
            
            # Calculate monthly cost (normalize to monthly)
            monthly_cost = Decimal(str(median_amount))
            if cadence == 'weekly':
                monthly_cost = monthly_cost * Decimal('4.33')
            elif cadence == 'bi-weekly':
                monthly_cost = monthly_cost * Decimal('2.17')
            elif cadence == 'every_4_weeks':
                # 13 payments per year (52/4) → monthly = amount * 13/12
                monthly_cost = monthly_cost * Decimal('13') / Decimal('12')
            elif cadence == 'bi-monthly':
                monthly_cost = monthly_cost / Decimal('2')
            elif cadence == 'quarterly':
                monthly_cost = monthly_cost / Decimal('3')
            
            subscriptions.append({
                'merchant': merchant,
                'original_merchant': last_transaction.merchant or merchant,
                'amount': Decimal(str(median_amount)),
                'monthly_cost': monthly_cost,
                'cadence': cadence,
                'cadence_approximate': cadence_approximate,
                'transaction_count': len(txns_sorted),
                'last_transaction_date': last_activity_date,
                'next_expected_date': next_expected_date,
                'category': last_transaction.category,
            })
        
        # Sort by monthly cost (descending)
        subscriptions.sort(key=lambda x: x['monthly_cost'], reverse=True)
        
        return subscriptions


insights_service = InsightsService()

