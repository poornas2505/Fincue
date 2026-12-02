#!/usr/bin/env python3
"""
Backfill categories for existing transactions.

This script categorizes all transactions that don't have categories yet
using the hybrid rule-based + AI approach.

Usage:
    python3 scripts/backfill_categories.py [--dry-run] [--limit N]
"""
import sys
import argparse
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import SessionLocal
from app.models import Transaction
from app.services.categorization import categorization_service
from datetime import datetime


def backfill_categories(dry_run: bool = False, limit: int | None = None):
    """Backfill categories for transactions without categories."""
    db = SessionLocal()
    
    try:
        # Find transactions without categories or with "Other" category
        query = db.query(Transaction).filter(
            Transaction.is_removed == False
        ).filter(
            (Transaction.category.is_(None)) | 
            (Transaction.category == '') |
            (Transaction.category == 'Other')
        )
        
        if limit:
            query = query.limit(limit)
        
        transactions = query.all()
        
        total = len(transactions)
        print(f"Found {total} transactions to categorize")
        
        if total == 0:
            print("No transactions need categorization!")
            return
        
        if dry_run:
            print("\n=== DRY RUN MODE - No changes will be saved ===\n")
        
        # Categorize transactions
        categorized = 0
        rule_based = 0
        ai_based = 0
        errors = 0
        
        for i, txn in enumerate(transactions, 1):
            try:
                # Check if rule-based can handle it
                rule_category = categorization_service.categorize_by_rules(
                    txn.merchant_normalized or txn.merchant
                )
                
                merchant_name = txn.merchant_normalized or txn.merchant
                if rule_category:
                    new_category = rule_category
                    rule_based += 1
                    method = "rule"
                elif categorization_service.cached_category(merchant_name, db):
                    new_category = categorization_service.cached_category(merchant_name, db)
                    method = "cache"
                else:
                    new_category = categorization_service.categorize_transaction(
                        merchant=merchant_name,
                        amount=txn.amount,
                        existing_description=txn.merchant,
                        db=db,
                    )
                    ai_based += 1
                    method = "AI"
                
                # Update transaction
                old_category = txn.category or "None"
                
                if not dry_run:
                    txn.category = new_category
                    txn.updated_at = datetime.utcnow()
                
                categorized += 1
                
                # Progress indicator
                if i % 10 == 0 or i == total:
                    print(f"Progress: {i}/{total} ({i*100//total}%)")
                
                # Show sample categorizations
                if i <= 20 or (i % 50 == 0):
                    print(f"  [{method}] {txn.merchant or 'Unknown':40s} -> {new_category}")
                
            except Exception as e:
                errors += 1
                print(f"  ERROR: Failed to categorize transaction {txn.id}: {e}")
        
        # Commit changes
        if not dry_run:
            db.commit()
            print(f"\n✓ Successfully categorized {categorized} transactions!")
        else:
            print(f"\n✓ Would categorize {categorized} transactions (dry run)")
        
        # Summary
        print(f"\nSummary:")
        print(f"  Total processed: {total}")
        print(f"  Rule-based: {rule_based} (free)")
        print(f"  AI-based: {ai_based} (~${ai_based * 0.0001:.4f} estimated cost)")
        print(f"  Errors: {errors}")
        
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Backfill categories for existing transactions"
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
    print("Transaction Category Backfill")
    print("=" * 70)
    print()
    
    backfill_categories(dry_run=args.dry_run, limit=args.limit)


if __name__ == '__main__':
    main()


