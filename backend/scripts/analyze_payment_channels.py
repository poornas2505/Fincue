#!/usr/bin/env python3
"""
Analyze payment channels in Plaid transaction data.

This script examines the raw_json to see what fields Plaid provides
for identifying online vs in-store transactions.
"""
import sys
import json
from pathlib import Path
from collections import defaultdict, Counter

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import SessionLocal
from app.models import Transaction


def analyze_payment_channels():
    """Analyze payment channel data in transactions."""
    db = SessionLocal()
    
    try:
        # Get sample transactions with raw_json
        transactions = db.query(Transaction).filter(
            Transaction.is_removed == False,
            Transaction.raw_json.isnot(None)
        ).limit(100).all()
        
        print(f"Analyzing {len(transactions)} transactions...\n")
        print("=" * 70)
        print("PAYMENT CHANNEL ANALYSIS")
        print("=" * 70)
        print()
        
        payment_channels = Counter()
        has_location_count = 0
        no_location_count = 0
        online_merchants = []
        in_store_merchants = []
        
        # Sample transactions to examine structure
        sample_txns = []
        
        for txn in transactions:
            raw_json = txn.raw_json
            
            # Check for payment_channel field
            payment_channel = raw_json.get('payment_channel') if isinstance(raw_json, dict) else None
            
            # Check location data
            has_location = False
            if isinstance(raw_json, dict):
                location = raw_json.get('location')
                if location and isinstance(location, dict):
                    if location.get('city') or location.get('region') or location.get('state'):
                        has_location = True
            
            if has_location:
                has_location_count += 1
            else:
                no_location_count += 1
            
            if payment_channel:
                payment_channels[payment_channel] += 1
                
                if payment_channel == 'online':
                    online_merchants.append({
                        'merchant': txn.merchant,
                        'category': txn.category,
                        'has_location': has_location
                    })
                elif payment_channel == 'in store':
                    in_store_merchants.append({
                        'merchant': txn.merchant,
                        'category': txn.category,
                        'has_location': has_location
                    })
            
            # Collect sample transactions to see structure
            if len(sample_txns) < 5:
                sample_txns.append({
                    'merchant': txn.merchant,
                    'payment_channel': payment_channel,
                    'has_location': has_location,
                    'raw_keys': list(raw_json.keys()) if isinstance(raw_json, dict) else []
                })
        
        # Print results
        print("Payment Channel Distribution:")
        if payment_channels:
            for channel, count in payment_channels.most_common():
                print(f"  {channel}: {count}")
        else:
            print("  No payment_channel field found in transactions")
        print()
        
        print("Location Data:")
        print(f"  Transactions with location: {has_location_count}")
        print(f"  Transactions without location: {no_location_count}")
        print()
        
        if online_merchants:
            print("Sample ONLINE transactions:")
            for txn in online_merchants[:10]:
                loc_status = "has location" if txn['has_location'] else "no location"
                print(f"  {txn['merchant']:40s} [{txn['category']:20s}] - {loc_status}")
            print()
        
        if in_store_merchants:
            print("Sample IN-STORE transactions:")
            for txn in in_store_merchants[:10]:
                loc_status = "has location" if txn['has_location'] else "no location"
                print(f"  {txn['merchant']:40s} [{txn['category']:20s}] - {loc_status}")
            print()
        
        print("Sample Transaction Structure:")
        for i, txn in enumerate(sample_txns[:3], 1):
            print(f"\nTransaction {i}: {txn['merchant']}")
            print(f"  Payment Channel: {txn['payment_channel']}")
            print(f"  Has Location: {txn['has_location']}")
            print(f"  Available Fields: {', '.join(txn['raw_keys'][:20])}")
        
        print()
        print("=" * 70)
        print("IDENTIFICATION STRATEGY:")
        print("=" * 70)
        print()
        print("1. PRIMARY: Use payment_channel field from Plaid")
        print("   - 'online' = Online transaction")
        print("   - 'in store' = In-store transaction")
        print("   - 'other' = Other (may need additional logic)")
        print()
        print("2. SECONDARY: Location data presence")
        print("   - Has location (city/state) = Likely in-store")
        print("   - No location = Likely online (but not always)")
        print()
        print("3. TERTIARY: Merchant name patterns")
        print("   - Known online retailers (Amazon, etc.)")
        print("   - Payment processors (PayPal, Venmo, Zelle)")
        print("=" * 70)
        
    finally:
        db.close()


if __name__ == '__main__':
    analyze_payment_channels()
