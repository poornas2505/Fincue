#!/usr/bin/env python3
"""
Backfill is_online flag for existing transactions.

This script detects if transactions occurred online based on:
1. Plaid's payment_channel field (primary)
2. Location data presence (secondary)
3. Merchant name patterns (tertiary)

Usage:
    python3 scripts/backfill_is_online.py [--dry-run] [--limit N]
"""
import sys
import argparse
import re
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import SessionLocal
from app.models import Transaction
from datetime import datetime


def detect_is_online(txn: Transaction) -> bool | None:
    """
    Detect if transaction occurred online.
    Returns: True (online), False (in-store), or None (unknown)
    """
    raw_json = txn.raw_json
    if not raw_json or not isinstance(raw_json, dict):
        return None
    
    # PRIMARY METHOD: Use Plaid's payment_channel field
    payment_channel = raw_json.get('payment_channel')
    if payment_channel:
        if payment_channel.lower() == 'online':
            return True
        elif payment_channel.lower() == 'in store':
            return False
        # If 'other', fall through to secondary methods
    
    # SECONDARY METHOD: Use location data and merchant patterns
    # Check if location data exists
    has_location = False
    try:
        location = raw_json.get('location')
        if location and isinstance(location, dict):
            if location.get('city') or location.get('region') or location.get('state'):
                has_location = True
    except Exception:
        pass
    
    # Also check stored location fields (if migration ran)
    if not has_location:
        try:
            if getattr(txn, 'city', None) or getattr(txn, 'state', None):
                has_location = True
        except Exception:
            pass
    
    merchant = (txn.merchant_normalized or txn.merchant or '').lower()
    category = (txn.category or '').lower()
    
    # Expanded online merchant/pattern detection
    online_patterns = [
        r'amazon|amzn',
        r'paypal',
        r'venmo',
        r'zelle',
        r'apple\.com|apple store',
        r'google',
        r'netflix',
        r'spotify',
        r'uber',
        r'lyft',
        r'doordash',
        r'grubhub|grub hub',
        r'instacart',
        r'shopify',
        r'\.com',
        r'\.net',
        r'\.org',
        r'online',
        r'website',
        r'web payment',
        r'internet',
        r'ecommerce',
        r'digital',
        r'subscription',
        r'recurring',
        r'auto pay|autopay',
        r'bill pay|billpay',
        r'ach',
        r'wire transfer',
        r'electronic',
    ]
    
    # Online categories (from Plaid or our categorization)
    online_categories = [
        'software',
        'subscription',
        'streaming',
        'internet',
        'telephone',
        'utilities',
        'bills',
        'transfer',
        'payment',
    ]
    
    # In-store indicators
    in_store_patterns = [
        r'atm',
        r'withdrawal',
        r'gas station|gas station',
        r'restaurant',
        r'grocery',
        r'pharmacy',
        r'convenience',
        r'fuel',
    ]
    
    is_known_online = any(re.search(pattern, merchant) for pattern in online_patterns)
    is_online_category = any(cat in category for cat in online_categories)
    is_in_store_pattern = any(re.search(pattern, merchant) for pattern in in_store_patterns)
    
    # Decision logic (more aggressive):
    # 1. If has location data -> likely in-store (unless strong online indicators)
    # 2. If known online merchant -> online
    # 3. If online category -> online
    # 4. If in-store pattern -> in-store
    # 5. If no location and no clear indicators -> default based on context
    
    if is_known_online or is_online_category:
        return True  # Strong online indicators
    
    if is_in_store_pattern:
        return False  # Strong in-store indicators
    
    if has_location:
        return False  # Has location, likely in-store
    
    # For transactions without location and no clear patterns:
    # If it's a bill payment, subscription, or transfer -> likely online
    if 'bill' in merchant or 'payment' in merchant or 'transfer' in merchant:
        return True
    
    # If merchant name suggests online (has .com, etc.) but wasn't caught by patterns
    if '.com' in merchant or '.net' in merchant or '.org' in merchant:
        return True
    
    # Default: if no location and merchant doesn't look like a physical store name
    # (no common store words), assume online for modern transactions
    physical_store_words = ['store', 'market', 'shop', 'restaurant', 'cafe', 'bar', 'gas', 'station']
    has_physical_words = any(word in merchant for word in physical_store_words)
    
    if not has_physical_words and not has_location:
        # No physical store indicators and no location -> likely online
        return True
    
    return None  # Truly unknown


def backfill_is_online(dry_run: bool = False, limit: int | None = None):
    """Backfill is_online flag for transactions."""
    db = SessionLocal()
    
    try:
        # Find transactions without is_online set but with raw_json
        query = db.query(Transaction).filter(
            Transaction.is_removed == False,
            Transaction.raw_json.isnot(None)
        )
        
        # Only process transactions where is_online is None
        # Note: This will work even if column doesn't exist yet (will be None)
        try:
            query = query.filter(Transaction.is_online.is_(None))
        except Exception:
            # Column doesn't exist yet, that's okay - we'll process all
            pass
        
        if limit:
            query = query.limit(limit)
        
        transactions = query.all()
        
        total = len(transactions)
        print(f"Found {total} transactions to analyze for online status")
        
        if total == 0:
            print("No transactions need is_online backfill!")
            return
        
        if dry_run:
            print("\n=== DRY RUN MODE - No changes will be saved ===\n")
        
        # Process transactions
        updated = 0
        online_count = 0
        in_store_count = 0
        unknown_count = 0
        errors = 0
        
        for i, txn in enumerate(transactions, 1):
            try:
                is_online = detect_is_online(txn)
                
                if is_online is not None:
                    if not dry_run:
                        txn.is_online = is_online
                        txn.updated_at = datetime.utcnow()
                    
                    updated += 1
                    
                    if is_online:
                        online_count += 1
                    else:
                        in_store_count += 1
                    
                    # Show sample updates
                    if i <= 20 or (i % 50 == 0):
                        status = "ONLINE" if is_online else "IN-STORE"
                        print(f"  [{i}] {txn.merchant or 'Unknown':40s} -> {status}")
                else:
                    unknown_count += 1
                
                # Progress indicator
                if i % 100 == 0 or i == total:
                    print(f"Progress: {i}/{total} ({i*100//total}%)")
                
            except Exception as e:
                errors += 1
                print(f"  ERROR: Failed to process transaction {txn.id}: {e}")
        
        # Commit changes
        if not dry_run:
            db.commit()
            print(f"\n✓ Successfully updated {updated} transactions!")
        else:
            print(f"\n✓ Would update {updated} transactions (dry run)")
        
        # Summary
        print(f"\nSummary:")
        print(f"  Total processed: {total}")
        print(f"  Tagged as ONLINE: {online_count}")
        print(f"  Tagged as IN-STORE: {in_store_count}")
        print(f"  Unknown (could not determine): {unknown_count}")
        print(f"  Updated: {updated}")
        print(f"  Errors: {errors}")
        
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Backfill is_online flag for existing transactions"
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
    print("Transaction Online Status Backfill")
    print("=" * 70)
    print()
    
    backfill_is_online(dry_run=args.dry_run, limit=args.limit)


if __name__ == '__main__':
    main()
