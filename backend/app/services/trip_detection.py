"""Trip detection service - detects trips based on transaction locations."""
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, date, timedelta
from collections import defaultdict
from uuid import UUID
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_

from app.models import Transaction, User, Trip, Account, Item

logger = logging.getLogger(__name__)


class TripDetectionService:
    """Service for detecting trips from transaction location data."""
    
    @staticmethod
    def get_trip_relevant_transaction_filter():
        """
        Get filter condition for transactions relevant to trips.
        Includes: all in-store transactions + online transactions for transportation/restaurants.
        """
        transportation_categories = ['Transportation', 'Taxi', 'Rideshare', 'Uber', 'Lyft', 'Car Rental', 'Rental Car', 'Airlines', 'Air Travel', 'Travel']
        restaurant_categories = ['Restaurants', 'Food and Drink', 'Fast Food', 'Coffee Shops', 'Dining']
        
        return or_(
            # In-store transactions
            Transaction.is_online == False,
            # Online transactions in transportation/restaurant categories
            and_(
                Transaction.is_online == True,
                or_(
                    *[Transaction.category.ilike(f'%{cat}%') for cat in transportation_categories + restaurant_categories]
                )
            )
        )
    
    @staticmethod
    def get_transaction_date(txn: Transaction) -> Optional[datetime]:
        """
        Get the effective transaction date (when it actually occurred).
        Uses authorized_date (pending_at) if available, otherwise falls back to posted_at.
        This represents when the transaction occurred from the consumer's perspective.
        
        Args:
            txn: Transaction object
        
        Returns:
            datetime object representing when transaction occurred, or None
        """
        # Prefer authorized_date (pending_at) as it's when transaction actually occurred
        if txn.pending_at:
            return txn.pending_at
        # Fallback to posted_at if authorized_date not available
        return txn.posted_at
    
    @staticmethod
    def extract_location_from_transaction(txn: Transaction) -> Optional[Dict[str, Any]]:
        """
        Extract location information from transaction.
        First tries stored fields (city, state, country), then falls back to raw_json.
        Returns dict with 'state', 'city', 'address' if available.
        """
        # First try stored location fields
        state = txn.state
        city = txn.city
        
        # If we have state from stored fields, use them (address only in raw_json)
        if state:
            address = None
            # Try to get address from raw_json if available
            try:
                if txn.raw_json and isinstance(txn.raw_json, dict):
                    location = txn.raw_json.get('location')
                    if location and isinstance(location, dict):
                        address = location.get('address')
            except Exception:
                pass
            
            return {
                'state': str(state).upper()[:2] if len(str(state)) >= 2 else str(state).upper(),
                'city': str(city) if city else None,
                'address': str(address) if address else None
            }
        
        # Fallback to raw_json for old transactions
        if not txn.raw_json:
            return None
        
        try:
            location = txn.raw_json.get('location')
            if not location:
                return None
            
            # Handle both dict and object formats
            if isinstance(location, dict):
                state = location.get('region') or location.get('state')
                city = location.get('city')
                address = location.get('address')
            else:
                # Plaid SDK object
                state = getattr(location, 'region', None) or getattr(location, 'state', None)
                city = getattr(location, 'city', None)
                address = getattr(location, 'address', None)
            
            if state:
                return {
                    'state': str(state).upper()[:2] if state else None,
                    'city': str(city) if city else None,
                    'address': str(address) if address else None
                }
        except Exception as e:
            logger.debug(f"Error extracting location from transaction {txn.id}: {e}")
        
        return None
    
    @staticmethod
    def detect_potential_trips(
        db: Session,
        user_id: UUID,
        home_state: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Detect potential trips by analyzing transaction locations.
        
        Args:
            db: Database session
            user_id: User ID to analyze
            home_state: User's home state (from user profile)
        
        Returns:
            List of potential trips with state, date range, and transaction count
        """
        # Get user's home state from profile if not provided
        if not home_state:
            user = db.query(User).filter(User.id == user_id).first()
            if user:
                home_state = user.state
        
        # Get all transactions with location data in the last 90 days (using effective transaction date)
        cutoff_date = datetime.utcnow() - timedelta(days=90)
        
        # Query transactions that might be in range (check both pending_at and posted_at)
        candidate_transactions = db.query(Transaction).join(Account).join(Item).filter(
            Item.user_id == user_id,
            Transaction.is_removed == False,
            Transaction.is_pending == False,
            Transaction.amount < 0,  # Only expenses
            Transaction.trip_id.is_(None),  # Not already assigned to a trip
            or_(
                and_(
                    Transaction.pending_at.isnot(None),
                    Transaction.pending_at >= cutoff_date
                ),
                and_(
                    Transaction.pending_at.is_(None),
                    Transaction.posted_at >= cutoff_date
                )
            )
        ).all()
        
        # Filter by effective transaction date
        transactions = [
            txn for txn in candidate_transactions
            if TripDetectionService.get_transaction_date(txn) and
               TripDetectionService.get_transaction_date(txn) >= cutoff_date
        ]
        
        # Sort by effective transaction date
        transactions.sort(key=lambda t: TripDetectionService.get_transaction_date(t) or datetime.min)
        
        # Group transactions by state and date
        state_transactions: Dict[str, List[Transaction]] = defaultdict(list)
        
        for txn in transactions:
            location = TripDetectionService.extract_location_from_transaction(txn)
            if location and location.get('state'):
                state = location['state']
                # Only consider transactions in different states (if home_state is known)
                if not home_state or state != home_state.upper():
                    state_transactions[state].append(txn)
        
        # Group consecutive days in same state as potential trips
        potential_trips = []
        
        for state, txns in state_transactions.items():
            if len(txns) < 2:  # Need at least 2 transactions to consider it a trip
                continue
            
            # Sort by effective transaction date
            txns.sort(key=lambda t: TripDetectionService.get_transaction_date(t) or datetime.min)
            
            # Group into date ranges (allowing gaps of up to 1 day)
            date_ranges = []
            current_range_start = None
            current_range_end = None
            
            for txn in txns:
                txn_date_obj = TripDetectionService.get_transaction_date(txn)
                txn_date = txn_date_obj.date() if txn_date_obj else None
                if not txn_date:
                    continue
                
                if current_range_start is None:
                    current_range_start = txn_date
                    current_range_end = txn_date
                else:
                    # If gap is 1 day or less, extend the range
                    days_diff = (txn_date - current_range_end).days
                    if days_diff <= 1:
                        current_range_end = txn_date
                    else:
                        # Save current range and start new one
                        if current_range_start and current_range_end:
                            date_ranges.append((current_range_start, current_range_end))
                        current_range_start = txn_date
                        current_range_end = txn_date
            
            # Add last range
            if current_range_start and current_range_end:
                date_ranges.append((current_range_start, current_range_end))
            
            # Create potential trip for each date range
            for start_date, end_date in date_ranges:
                # Get transactions in this date range (using effective transaction date)
                range_txns = []
                for t in txns:
                    txn_date_obj = TripDetectionService.get_transaction_date(t)
                    if txn_date_obj and start_date <= txn_date_obj.date() <= end_date:
                        range_txns.append(t)
                
                if len(range_txns) >= 2:  # At least 2 transactions
                    total_amount = sum(abs(float(t.amount)) for t in range_txns)
                    
                    potential_trips.append({
                        'state': state,
                        'start_date': start_date.isoformat(),
                        'end_date': end_date.isoformat(),
                        'transaction_count': len(range_txns),
                        'total_amount': total_amount,
                        'transaction_ids': [t.id for t in range_txns]
                    })
        
        # Sort by start date (most recent first)
        potential_trips.sort(key=lambda x: x['start_date'], reverse=True)
        
        return potential_trips
    
    @staticmethod
    def detect_travel_category_transactions(
        db: Session,
        user_id: UUID
    ) -> List[Dict[str, Any]]:
        """
        Detect transactions with travel-related categories that aren't already linked to a trip.
        
        Returns:
            List of transactions with travel categories
        """
        # Travel-related category patterns
        travel_categories = [
            'Travel',
            'Hotels',
            'Airlines',
            'Air Travel',
            'Lodging',
            'Rental Car',
            'Car Rental',
            'Taxi',
            'Rideshare',
            'Cruise',
            'Travel Agent',
            'Vacation',
            'Resort'
        ]
        
        # Get all transactions for user that match travel categories
        transactions = db.query(Transaction).join(Account).join(Item).filter(
            Item.user_id == user_id,
            Transaction.is_removed == False,
            Transaction.trip_id.is_(None),  # Not already linked to a trip
            or_(*[Transaction.category.ilike(f'%{cat}%') for cat in travel_categories])
        ).all()
        
        # Sort by effective transaction date (most recent first)
        transactions.sort(
            key=lambda t: TripDetectionService.get_transaction_date(t) or datetime.min,
            reverse=True
        )
        
        result = []
        for txn in transactions:
            # Use effective transaction date (authorized_date if available, else posted_at)
            effective_date = TripDetectionService.get_transaction_date(txn)
            result.append({
                'id': txn.id,
                'merchant': txn.merchant_normalized or txn.merchant,
                'category': txn.category,
                'amount': float(abs(txn.amount)),
                'posted_at': txn.posted_at.isoformat() if txn.posted_at else None,
                'date': effective_date.date().isoformat() if effective_date else None
            })
        
        return result
    
    @staticmethod
    def get_trips_after_date(
        db: Session,
        user_id: UUID,
        after_date: date
    ) -> List[Trip]:
        """
        Get all confirmed trips that started on or after the given date.
        
        Args:
            db: Database session
            user_id: User ID
            after_date: Date to filter trips (returns trips with start_date >= after_date)
        
        Returns:
            List of Trip objects sorted by start_date (most recent first)
        """
        trips = db.query(Trip).filter(
            Trip.user_id == user_id,
            Trip.is_confirmed == True,
            Trip.start_date >= after_date
        ).order_by(Trip.start_date.desc()).all()
        
        return trips
    
    @staticmethod
    def confirm_trip(
        db: Session,
        user_id: UUID,
        location: str,
        start_date: date,
        end_date: date,
        transaction_ids: List[int],
        name: Optional[str] = None,
        existing_trip_id: Optional[UUID] = None
    ) -> Trip:
        """
        Confirm a trip and link transactions to it.
        Also automatically links all in-store expenses during the trip dates.
        
        Args:
            db: Database session
            user_id: User ID
            location: Location where trip occurred (free-form text)
            start_date: Trip start date
            end_date: Trip end date
            transaction_ids: List of transaction IDs to link to this trip (including the travel category transaction)
            name: Optional label/name for the trip
            existing_trip_id: Optional ID of existing trip to add transactions to (instead of creating new trip)
        
        Returns:
            Trip object (existing or newly created)
        """
        # If existing_trip_id is provided, use that trip
        if existing_trip_id:
            trip = db.query(Trip).filter(
                Trip.id == existing_trip_id,
                Trip.user_id == user_id,
                Trip.is_confirmed == True
            ).first()
            
            if not trip:
                raise ValueError(f"Trip {existing_trip_id} not found or doesn't belong to user")
            
            # Link specified transactions to the existing trip
            specified_transactions = db.query(Transaction).join(Account).join(Item).filter(
                Transaction.id.in_(transaction_ids),
                Item.user_id == user_id
            ).all()
            
            for txn in specified_transactions:
                txn.trip_id = trip.id
            
            # Also automatically link relevant expenses during the trip dates
            # Include: all in-store transactions, plus online transactions for transportation/restaurants
            # Use effective transaction date (authorized_date if available, else posted_at)
            start_datetime = datetime.combine(trip.start_date, datetime.min.time())
            end_datetime = datetime.combine(trip.end_date, datetime.max.time())
            
            # Get all candidate transactions (not already linked, not removed)
            # Include: in-store transactions OR online transactions in transportation/restaurant categories
            candidate_transactions = db.query(Transaction).join(Account).join(Item).filter(
                Item.user_id == user_id,
                Transaction.is_removed == False,
                Transaction.trip_id.is_(None),  # Not already linked to a trip
                TripDetectionService.get_trip_relevant_transaction_filter(),  # In-store OR online transportation/restaurants
                # Include transactions where either date field might be in the range
                or_(
                    and_(
                        Transaction.pending_at.isnot(None),
                        Transaction.pending_at >= start_datetime,
                        Transaction.pending_at <= end_datetime
                    ),
                    and_(
                        Transaction.pending_at.is_(None),
                        Transaction.posted_at.isnot(None),
                        Transaction.posted_at >= start_datetime,
                        Transaction.posted_at <= end_datetime
                    )
                )
            ).all()
            
            # Double-check with effective transaction date to ensure accuracy
            relevant_transactions = [
                txn for txn in candidate_transactions
                if TripDetectionService.get_transaction_date(txn) and
                   start_datetime <= TripDetectionService.get_transaction_date(txn) <= end_datetime
            ]
            
            for txn in relevant_transactions:
                txn.trip_id = trip.id
            
            db.commit()
            db.refresh(trip)
            return trip
        
        # Otherwise, create new trip or find existing one
        # Check if trip already exists (by name and dates, or by location and dates if no name)
        # Priority: if name is provided, match by name+dates; otherwise match by location+dates
        if name:
            existing_trip = db.query(Trip).filter(
                Trip.user_id == user_id,
                Trip.name == name,
                Trip.start_date == start_date,
                Trip.end_date == end_date,
                Trip.is_confirmed == True
            ).first()
        else:
            # If no name, check by location and dates
            existing_trip = db.query(Trip).filter(
                Trip.user_id == user_id,
                Trip.location == location,
                Trip.start_date == start_date,
                Trip.end_date == end_date,
                Trip.is_confirmed == True
            ).first()
        
        if existing_trip:
            trip = existing_trip
            # Update location if different (in case we matched by name)
            if location != trip.location:
                trip.location = location
        else:
            trip = Trip(
                user_id=user_id,
                name=name,
                location=location,
                start_date=start_date,
                end_date=end_date,
                is_confirmed=True
            )
            db.add(trip)
            db.flush()  # Get trip ID
        
        # Link specified transactions to trip (including the travel category transaction)
        specified_transactions = db.query(Transaction).join(Account).join(Item).filter(
            Transaction.id.in_(transaction_ids),
            Item.user_id == user_id
        ).all()
        
        for txn in specified_transactions:
            txn.trip_id = trip.id
        
        # Also automatically link relevant expenses during the trip dates
        # Include: all in-store transactions + online transactions for transportation/restaurants
        # Use effective transaction date (authorized_date if available, else posted_at)
        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(end_date, datetime.max.time())
        
        # Get all candidate transactions (not already linked, not removed)
        # We need to check both pending_at and posted_at, so we query broadly and filter precisely
        candidate_transactions = db.query(Transaction).join(Account).join(Item).filter(
            Item.user_id == user_id,
            Transaction.is_removed == False,
            Transaction.trip_id.is_(None),  # Not already linked to a trip
            TripDetectionService.get_trip_relevant_transaction_filter(),  # In-store OR online transportation/restaurants
            # Include transactions where either date field might be in the range
            # This covers: pending_at in range, or (pending_at is None and posted_at in range)
            or_(
                and_(
                    Transaction.pending_at.isnot(None),
                    Transaction.pending_at >= start_datetime,
                    Transaction.pending_at <= end_datetime
                ),
                and_(
                    Transaction.pending_at.is_(None),
                    Transaction.posted_at.isnot(None),
                    Transaction.posted_at >= start_datetime,
                    Transaction.posted_at <= end_datetime
                )
            )
        ).all()
        
        # Double-check with effective transaction date to ensure accuracy
        # (This handles edge cases where pending_at exists but is outside range but posted_at is in range)
        relevant_transactions = [
            txn for txn in candidate_transactions
            if TripDetectionService.get_transaction_date(txn) and
               start_datetime <= TripDetectionService.get_transaction_date(txn) <= end_datetime
        ]
        
        for txn in relevant_transactions:
            txn.trip_id = trip.id
        
        db.commit()
        db.refresh(trip)
        
        # Merge any duplicate trips (same name and dates)
        trip = TripDetectionService.merge_duplicate_trips(db, user_id, trip.id)
        
        return trip
    
    @staticmethod
    def get_trip_expenses(
        db: Session,
        user_id: UUID,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> List[Dict[str, Any]]:
        """
        Get trip expenses grouped by trip.
        
        Args:
            db: Database session
            user_id: User ID
            start_date: Optional start date filter
            end_date: Optional end date filter
        
        Returns:
            List of trips with expense summaries
        """
        query = db.query(Trip).filter(
            Trip.user_id == user_id,
            Trip.is_confirmed == True
        )
        
        if start_date:
            query = query.filter(Trip.start_date >= start_date)
        if end_date:
            query = query.filter(Trip.end_date <= end_date)
        
        trips = query.order_by(Trip.start_date.desc()).all()
        
        result = []
        for trip in trips:
            # Get transactions for this trip
            transactions = db.query(Transaction).join(Account).join(Item).filter(
                Transaction.trip_id == trip.id,
                Item.user_id == user_id,
                Transaction.is_removed == False,
                Transaction.is_pending == False
            ).all()
            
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
    
    @staticmethod
    def merge_duplicate_trips(
        db: Session,
        user_id: UUID,
        trip_id: UUID
    ) -> Trip:
        """
        Merge duplicate trips (same name and location) into the specified trip.
        Moves all transactions from duplicate trips to the target trip and deletes duplicates.
        
        Args:
            db: Database session
            user_id: User ID
            trip_id: Trip ID to keep (merge others into this one)
        
        Returns:
            The kept Trip object (with merged transactions)
        """
        trip = db.query(Trip).filter(
            Trip.id == trip_id,
            Trip.user_id == user_id
        ).first()
        
        if not trip:
            return trip
        
        # Find all trips with the same name and location (excluding the current trip)
        # Handle None name case - if name is None, only match other None names
        if trip.name:
            duplicate_trips = db.query(Trip).filter(
                Trip.user_id == user_id,
                Trip.id != trip_id,
                Trip.name == trip.name,
                Trip.location == trip.location,
                Trip.is_confirmed == True
            ).all()
        else:
            # If name is None, match trips with None name and same location
            duplicate_trips = db.query(Trip).filter(
                Trip.user_id == user_id,
                Trip.id != trip_id,
                Trip.name.is_(None),
                Trip.location == trip.location,
                Trip.is_confirmed == True
            ).all()
        
        if not duplicate_trips:
            return trip
        
        # Move all transactions from duplicate trips to the kept trip
        for duplicate_trip in duplicate_trips:
            transactions = db.query(Transaction).filter(
                Transaction.trip_id == duplicate_trip.id
            ).all()
            
            for txn in transactions:
                txn.trip_id = trip.id
            
            # Delete the duplicate trip
            db.delete(duplicate_trip)
        
        db.commit()
        db.refresh(trip)
        
        return trip
    
    @staticmethod
    def update_trip(
        db: Session,
        user_id: UUID,
        trip_id: UUID,
        name: Optional[str] = None,
        location: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> Trip:
        """
        Update trip details.
        If dates are changed, re-links transactions to only include those within the new date range.
        
        Args:
            db: Database session
            user_id: User ID
            trip_id: Trip ID to update
            name: Optional new name for the trip
            location: Optional new location for the trip
            start_date: Optional new start date
            end_date: Optional new end date
        
        Returns:
            Updated Trip object
        
        Raises:
            ValueError: If trip not found or doesn't belong to user
        """
        trip = db.query(Trip).filter(
            Trip.id == trip_id,
            Trip.user_id == user_id
        ).first()
        
        if not trip:
            raise ValueError(f"Trip {trip_id} not found or doesn't belong to user")
        
        # Check if dates are being changed
        dates_changed = False
        old_start_date = trip.start_date
        old_end_date = trip.end_date
        new_start_date = start_date if start_date is not None else trip.start_date
        new_end_date = end_date if end_date is not None else trip.end_date
        
        if (start_date is not None and start_date != old_start_date) or \
           (end_date is not None and end_date != old_end_date):
            dates_changed = True
        
        # Update fields if provided
        if name is not None:
            trip.name = name
        if location is not None:
            trip.location = location
        if start_date is not None:
            trip.start_date = start_date
        if end_date is not None:
            trip.end_date = end_date
        
        # If dates changed, re-link transactions based on new date range
        if dates_changed:
            # Convert new dates to datetime for comparison
            new_start_datetime = datetime.combine(new_start_date, datetime.min.time())
            new_end_datetime = datetime.combine(new_end_date, datetime.max.time())
            
            # Get all transactions currently linked to this trip
            current_trip_transactions = db.query(Transaction).join(Account).join(Item).filter(
                Transaction.trip_id == trip_id,
                Item.user_id == user_id
            ).all()
            
            # Separate transactions into those to keep and those to unlink
            # Keep travel category transactions even if slightly outside date range (they were explicitly added)
            # Only unlink transactions that are clearly outside the date range
            travel_categories = ['Travel', 'Hotels', 'Airlines', 'Air Travel', 'Lodging', 
                              'Rental Car', 'Car Rental', 'Taxi', 'Rideshare', 'Cruise', 
                              'Travel Agent', 'Vacation', 'Resort']
            
            transactions_to_unlink = []
            transactions_to_keep = []
            
            for txn in current_trip_transactions:
                txn_date = TripDetectionService.get_transaction_date(txn)
                is_travel_category = txn.category and any(
                    cat.lower() in txn.category.lower() for cat in travel_categories
                )
                
                # Keep travel category transactions unless they're way outside the range
                if is_travel_category:
                    # Allow some flexibility for travel transactions (keep if within 7 days of range)
                    if txn_date:
                        days_before = (new_start_datetime - txn_date).days
                        days_after = (txn_date - new_end_datetime).days
                        if days_before <= 7 and days_after <= 7:
                            transactions_to_keep.append(txn)
                            continue
                
                # For other transactions, unlink if outside date range
                if not txn_date or txn_date < new_start_datetime or txn_date > new_end_datetime:
                    transactions_to_unlink.append(txn)
                else:
                    transactions_to_keep.append(txn)
            
            # Unlink transactions that are outside the new date range
            for txn in transactions_to_unlink:
                txn.trip_id = None
            
            # Link all relevant transactions within the new date range that aren't already linked to another trip
            # Include: all in-store transactions + online transactions for transportation/restaurants
            # Get all candidate transactions (not already linked, not removed)
            candidate_transactions = db.query(Transaction).join(Account).join(Item).filter(
                Item.user_id == user_id,
                Transaction.is_removed == False,
                Transaction.trip_id.is_(None),  # Not already linked to a trip
                TripDetectionService.get_trip_relevant_transaction_filter(),  # In-store OR online transportation/restaurants
                # Include transactions where either date field might be in the range
                # This covers: pending_at in range, or (pending_at is None and posted_at in range)
                or_(
                    and_(
                        Transaction.pending_at.isnot(None),
                        Transaction.pending_at >= new_start_datetime,
                        Transaction.pending_at <= new_end_datetime
                    ),
                    and_(
                        Transaction.pending_at.is_(None),
                        Transaction.posted_at.isnot(None),
                        Transaction.posted_at >= new_start_datetime,
                        Transaction.posted_at <= new_end_datetime
                    )
                )
            ).all()
            
            # Double-check with effective transaction date to ensure accuracy and link
            for txn in candidate_transactions:
                txn_date = TripDetectionService.get_transaction_date(txn)
                if txn_date and new_start_datetime <= txn_date <= new_end_datetime:
                    txn.trip_id = trip.id
        
        db.commit()
        db.refresh(trip)
        
        # After update, check if this trip now matches other trips (same name and dates)
        # and merge them if so
        trip = TripDetectionService.merge_duplicate_trips(db, user_id, trip.id)
        
        return trip
    
    @staticmethod
    def relink_trip_transactions(
        db: Session,
        user_id: UUID,
        trip_id: UUID
    ) -> Trip:
        """
        Re-link transactions for a trip based on effective transaction dates.
        Useful for fixing trips that were created with incorrect date matching.
        
        Args:
            db: Database session
            user_id: User ID
            trip_id: Trip ID to re-link
        
        Returns:
            Updated Trip object
        
        Raises:
            ValueError: If trip not found or doesn't belong to user
        """
        trip = db.query(Trip).filter(
            Trip.id == trip_id,
            Trip.user_id == user_id
        ).first()
        
        if not trip:
            raise ValueError(f"Trip {trip_id} not found or doesn't belong to user")
        
        # Unlink all current transactions
        current_transactions = db.query(Transaction).filter(
            Transaction.trip_id == trip_id
        ).all()
        
        for txn in current_transactions:
            txn.trip_id = None
        
        # The session does not autoflush, so write the unlinks now. Otherwise
        # the candidate query below still sees these rows as linked and skips them.
        db.flush()
        
        # Re-link transactions based on effective transaction date
        start_datetime = datetime.combine(trip.start_date, datetime.min.time())
        end_datetime = datetime.combine(trip.end_date, datetime.max.time())
        
        # Get all candidate transactions
        # Include: all in-store transactions + online transactions for transportation/restaurants
        candidate_transactions = db.query(Transaction).join(Account).join(Item).filter(
            Item.user_id == user_id,
            Transaction.is_removed == False,
            Transaction.trip_id.is_(None),  # Not already linked to a trip
            TripDetectionService.get_trip_relevant_transaction_filter(),  # In-store OR online transportation/restaurants
            # Include transactions where either date field might be in the range
            or_(
                and_(
                    Transaction.pending_at.isnot(None),
                    Transaction.pending_at >= start_datetime,
                    Transaction.pending_at <= end_datetime
                ),
                and_(
                    Transaction.pending_at.is_(None),
                    Transaction.posted_at.isnot(None),
                    Transaction.posted_at >= start_datetime,
                    Transaction.posted_at <= end_datetime
                )
            )
        ).all()
        
        # Link transactions that fall within the trip dates based on effective date
        for txn in candidate_transactions:
            txn_date = TripDetectionService.get_transaction_date(txn)
            if txn_date and start_datetime <= txn_date <= end_datetime:
                txn.trip_id = trip.id
        
        db.commit()
        db.refresh(trip)
        
        return trip


trip_detection_service = TripDetectionService()

