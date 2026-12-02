#!/usr/bin/env python3
"""
Analyze location data for in-store transactions.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import SessionLocal
from app.models import Transaction

def analyze():
    db = SessionLocal()
    try:
        # Get in-store transactions
        in_store = db.query(Transaction).filter(
            Transaction.is_removed == False,
            Transaction.is_online == False
        ).limit(50).all()
        
        print('=' * 70)
        print('IN-STORE TRANSACTIONS - LOCATION DATA ANALYSIS')
        print('=' * 70)
        print()
        
        with_stored = 0
        with_raw_only = 0
        without_any = 0
        
        for txn in in_store:
            has_stored = bool(txn.city or txn.state or txn.country)
            has_raw = False
            raw_loc = {}
            
            if txn.raw_json and isinstance(txn.raw_json, dict):
                loc = txn.raw_json.get('location')
                if loc and isinstance(loc, dict):
                    raw_loc = {
                        'city': loc.get('city'),
                        'state': loc.get('region') or loc.get('state'),
                        'country': loc.get('country'),
                        'address': loc.get('address')
                    }
                    if raw_loc['city'] or raw_loc['state'] or raw_loc['country']:
                        has_raw = True
            
            if has_stored:
                with_stored += 1
                stored_parts = [txn.city, txn.state, txn.country]
                stored_str = ', '.join([x for x in stored_parts if x])
                print(f'✓ {txn.merchant or "Unknown":40s} Stored: {stored_str}')
            elif has_raw:
                with_raw_only += 1
                raw_parts = [raw_loc['city'], raw_loc['state'], raw_loc['country']]
                raw_str = ', '.join([x for x in raw_parts if x])
                print(f'⚠ {txn.merchant or "Unknown":40s} In raw_json only: {raw_str}')
            else:
                without_any += 1
                print(f'✗ {txn.merchant or "Unknown":40s} No location data')
        
        print()
        print('=' * 70)
        print(f'Summary (sample of 50):')
        print(f'  With stored location: {with_stored}')
        print(f'  In raw_json only (not stored): {with_raw_only}')
        print(f'  No location at all: {without_any}')
        print('=' * 70)
        
    finally:
        db.close()

if __name__ == '__main__':
    analyze()
