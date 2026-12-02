#!/usr/bin/env python3
"""
Backfill location data (city, state, country) for existing transactions.

This script extracts location information from the raw_json field of transactions
and populates the city, state, and country columns.

Usage:
    python3 scripts/backfill_transaction_locations.py [--dry-run] [--limit N]
"""
import sys
import argparse
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import SessionLocal
from app.models import Transaction
from datetime import datetime


def extract_location_from_raw_json(raw_json):
    """Extract location data from transaction raw_json."""
    if not raw_json:
        return None, None, None
    
    try:
        location = raw_json.get('location')
        if not location:
            return None, None, None
        
        # Handle both dict and object formats
        if isinstance(location, dict):
            city = location.get('city')
            state = location.get('region') or location.get('state')
            country = location.get('country')
        else:
            # Plaid SDK object (shouldn't happen in stored JSON, but handle it)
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
        
        return city, state, country
    except Exception as e:
        return None, None, None


def backfill_locations(dry_run: bool = False, limit: int | None = None):
    """Backfill location data for transactions without location."""
    db = SessionLocal()
    
    try:
        # Find transactions without location data but with raw_json
        query = db.query(Transaction).filter(
            Transaction.is_removed == False,
            Transaction.raw_json.isnot(None)
        ).filter(
            (Transaction.city.is_(None)) & 
            (Transaction.state.is_(None)) & 
            (Transaction.country.is_(None))
        )
        
        if limit:
            query = query.limit(limit)
        
        transactions = query.all()
        
        total = len(transactions)
        print(f"Found {total} transactions to backfill location data")
        
        if total == 0:
            print("No transactions need location backfill!")
            return
        
        if dry_run:
            print("\n=== DRY RUN MODE - No changes will be saved ===\n")
        
        # Process transactions
        updated = 0
        with_location = 0
        without_location = 0
        errors = 0
        
        for i, txn in enumerate(transactions, 1):
            try:
                city, state, country = extract_location_from_raw_json(txn.raw_json)
                
                if city or state or country:
                    with_location += 1
                    
                    if not dry_run:
                        txn.city = city
                        txn.state = state
                        txn.country = country
                        txn.updated_at = datetime.utcnow()
                    
                    updated += 1
                    
                    # Show sample updates
                    if i <= 20 or (i % 50 == 0):
                        location_str = ", ".join(filter(None, [city, state, country]))
                        print(f"  [{i}] {txn.merchant or 'Unknown':40s} -> {location_str}")
                else:
                    without_location += 1
                
                # Progress indicator
                if i % 100 == 0 or i == total:
                    print(f"Progress: {i}/{total} ({i*100//total}%)")
                
            except Exception as e:
                errors += 1
                print(f"  ERROR: Failed to process transaction {txn.id}: {e}")
        
        # Commit changes
        if not dry_run:
            db.commit()
            print(f"\n✓ Successfully updated {updated} transactions with location data!")
        else:
            print(f"\n✓ Would update {updated} transactions with location data (dry run)")
        
        # Summary
        print(f"\nSummary:")
        print(f"  Total processed: {total}")
        print(f"  With location data: {with_location}")
        print(f"  Without location data: {without_location}")
        print(f"  Updated: {updated}")
        print(f"  Errors: {errors}")
        
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Backfill location data for existing transactions"
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Preview changes without saving to database'
    )
    parser.add_argument(
        '--limit',
        type=int,
        help='Limit number of transactions to process (for testing)'
    )
    
    args = parser.parse_args()
    
    print("=" * 70)
    print("Transaction Location Backfill")
    print("=" * 70)
    print()
    
    backfill_locations(dry_run=args.dry_run, limit=args.limit)


if __name__ == '__main__':
    main()
