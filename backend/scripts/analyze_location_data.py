#!/usr/bin/env python3
"""
Analyze how many transactions have location data available in raw_json.

This helps understand what percentage of transactions can be tagged with location.
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import SessionLocal
from app.models import Transaction
from collections import defaultdict


def analyze_location_data():
    """Analyze location data availability in transactions."""
    db = SessionLocal()
    
    try:
        # Get all non-removed transactions with raw_json
        transactions = db.query(Transaction).filter(
            Transaction.is_removed == False,
            Transaction.raw_json.isnot(None)
        ).all()
        
        total = len(transactions)
        print(f"Analyzing {total} transactions...\n")
        
        if total == 0:
            print("No transactions found!")
            return
        
        # Analyze location data
        has_location = 0
        has_city = 0
        has_state = 0
        has_country = 0
        has_full_location = 0  # city, state, and country
        
        location_by_category = defaultdict(int)
        no_location_by_category = defaultdict(int)
        
        sample_with_location = []
        sample_without_location = []
        
        for txn in transactions:
            has_any_location = False
            city = None
            state = None
            country = None
            
            try:
                if txn.raw_json and isinstance(txn.raw_json, dict):
                    location = txn.raw_json.get('location')
                    if location and isinstance(location, dict):
                        city = location.get('city')
                        state = location.get('region') or location.get('state')
                        country = location.get('country')
                        
                        if city or state or country:
                            has_location += 1
                            has_any_location = True
                            
                            if city:
                                has_city += 1
                            if state:
                                has_state += 1
                            if country:
                                has_country += 1
                            if city and state and country:
                                has_full_location += 1
                            
                            # Track by category
                            category = txn.category or 'Uncategorized'
                            location_by_category[category] += 1
                            
                            # Collect samples
                            if len(sample_with_location) < 10:
                                sample_with_location.append({
                                    'merchant': txn.merchant,
                                    'category': category,
                                    'city': city,
                                    'state': state,
                                    'country': country
                                })
            except Exception:
                pass
            
            if not has_any_location:
                category = txn.category or 'Uncategorized'
                no_location_by_category[category] += 1
                
                # Collect samples
                if len(sample_without_location) < 10:
                    sample_without_location.append({
                        'merchant': txn.merchant,
                        'category': category
                    })
        
        # Print results
        print("=" * 70)
        print("LOCATION DATA AVAILABILITY ANALYSIS")
        print("=" * 70)
        print()
        
        print(f"Total transactions analyzed: {total}")
        print(f"Transactions with location data: {has_location} ({has_location*100/total:.1f}%)")
        print(f"Transactions without location data: {total - has_location} ({(total-has_location)*100/total:.1f}%)")
        print()
        
        print("Location field breakdown:")
        print(f"  Has city: {has_city} ({has_city*100/total:.1f}%)")
        print(f"  Has state: {has_state} ({has_state*100/total:.1f}%)")
        print(f"  Has country: {has_country} ({has_country*100/total:.1f}%)")
        print(f"  Has all three: {has_full_location} ({has_full_location*100/total:.1f}%)")
        print()
        
        # Top categories with location
        if location_by_category:
            print("Top 10 categories WITH location data:")
            sorted_cats = sorted(location_by_category.items(), key=lambda x: x[1], reverse=True)[:10]
            for cat, count in sorted_cats:
                print(f"  {cat}: {count}")
            print()
        
        # Top categories without location
        if no_location_by_category:
            print("Top 10 categories WITHOUT location data:")
            sorted_cats = sorted(no_location_by_category.items(), key=lambda x: x[1], reverse=True)[:10]
            for cat, count in sorted_cats:
                print(f"  {cat}: {count}")
            print()
        
        # Sample transactions
        if sample_with_location:
            print("Sample transactions WITH location:")
            for sample in sample_with_location[:5]:
                loc_str = ", ".join(filter(None, [sample['city'], sample['state'], sample['country']]))
                print(f"  {sample['merchant']:40s} [{sample['category']:20s}] -> {loc_str}")
            print()
        
        if sample_without_location:
            print("Sample transactions WITHOUT location:")
            for sample in sample_without_location[:5]:
                print(f"  {sample['merchant']:40s} [{sample['category']:20s}]")
            print()
        
        print("=" * 70)
        print("NOTES:")
        print("- Plaid doesn't always provide location data")
        print("- Online purchases, transfers, and bill payments often lack location")
        print("- In-person transactions at physical merchants typically have location")
        print("- Location data availability varies by bank and transaction type")
        print("=" * 70)
        
    finally:
        db.close()


if __name__ == '__main__':
    analyze_location_data()
