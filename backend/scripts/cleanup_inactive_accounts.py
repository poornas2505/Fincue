#!/usr/bin/env python3
"""
Cleanup script for inactive accounts and orphaned data.
This script removes inactive accounts and their related data.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal
from app.models import User, Account, Item, Balance, Transaction, Holding, InvestmentTransaction, EventLog, RecurringItem
from sqlalchemy.orm import Session

def cleanup_inactive_accounts(dry_run=True):
    """Clean up inactive accounts and orphaned data."""
    db = SessionLocal()
    
    try:
        print("=" * 70)
        print("CLEANUP INACTIVE ACCOUNTS")
        print("=" * 70)
        
        if dry_run:
            print("🔍 DRY RUN MODE - No changes will be made")
        else:
            print("⚠️  LIVE MODE - Changes will be made")
        
        # Get all inactive accounts
        inactive_accounts = db.query(Account).filter(Account.is_active == False).all()
        print(f"\nFound {len(inactive_accounts)} inactive accounts")
        
        total_related_data = 0
        
        for account in inactive_accounts:
            print(f"\nAccount: {account.name} ({account.type})")
            print(f"  Item: {account.item_id}")
            
            # Count related data
            balances = db.query(Balance).filter(Balance.account_pk == account.id).count()
            transactions = db.query(Transaction).filter(Transaction.account_pk == account.id).count()
            holdings = db.query(Holding).filter(Holding.account_pk == account.id).count()
            inv_transactions = db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).count()
            recurring_items = db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).count()
            
            print(f"  Related data: {balances} balances, {transactions} transactions, {holdings} holdings, {inv_transactions} inv_txns, {recurring_items} recurring")
            
            total_related_data += balances + transactions + holdings + inv_transactions + recurring_items
            
            if not dry_run:
                # Delete related data
                db.query(Balance).filter(Balance.account_pk == account.id).delete()
                db.query(Transaction).filter(Transaction.account_pk == account.id).delete()
                db.query(Holding).filter(Holding.account_pk == account.id).delete()
                db.query(InvestmentTransaction).filter(InvestmentTransaction.account_pk == account.id).delete()
                db.query(RecurringItem).filter(RecurringItem.account_pk == account.id).delete()
                
                # Delete the account
                db.delete(account)
                print(f"  ✅ Deleted account and {balances + transactions + holdings + inv_transactions + recurring_items} related records")
        
        # Check for orphaned items (items with no accounts at all)
        print(f"\n" + "=" * 50)
        print("CHECKING FOR ORPHANED ITEMS")
        print("=" * 50)
        
        all_items = db.query(Item).all()
        orphaned_items = []
        
        for item in all_items:
            total_accounts = db.query(Account).filter(Account.item_id == item.id).count()
            if total_accounts == 0:
                orphaned_items.append(item)
                print(f"  Orphaned item: {item.id} ({item.institution_id})")
        
        if orphaned_items:
            print(f"\nFound {len(orphaned_items)} orphaned items")
            
            if not dry_run:
                for item in orphaned_items:
                    # Delete event logs for this item
                    event_logs = db.query(EventLog).filter(EventLog.item_id == item.id).count()
                    db.query(EventLog).filter(EventLog.item_id == item.id).delete()
                    
                    # Delete the item
                    db.delete(item)
                    print(f"  ✅ Deleted orphaned item {item.id} and {event_logs} event logs")
        
        if not dry_run:
            db.commit()
            print(f"\n✅ Cleanup completed successfully!")
            print(f"   - Deleted {len(inactive_accounts)} inactive accounts")
            print(f"   - Deleted {total_related_data} related records")
            print(f"   - Deleted {len(orphaned_items)} orphaned items")
        else:
            print(f"\n🔍 DRY RUN SUMMARY:")
            print(f"   - Would delete {len(inactive_accounts)} inactive accounts")
            print(f"   - Would delete {total_related_data} related records")
            print(f"   - Would delete {len(orphaned_items)} orphaned items")
            print(f"\nTo perform actual cleanup, run with --live flag")
        
    except Exception as e:
        print(f"❌ Error during cleanup: {e}")
        if not dry_run:
            db.rollback()
        raise
    finally:
        db.close()

def cleanup_orphaned_data(dry_run=True):
    """Clean up orphaned data that references non-existent accounts."""
    db = SessionLocal()
    
    try:
        print("=" * 70)
        print("CLEANUP ORPHANED DATA")
        print("=" * 70)
        
        if dry_run:
            print("🔍 DRY RUN MODE - No changes will be made")
        else:
            print("⚠️  LIVE MODE - Changes will be made")
        
        # Find orphaned balances
        orphaned_balances = db.query(Balance).filter(
            ~Balance.account_pk.in_(
                db.query(Account.id)
            )
        ).count()
        
        # Find orphaned transactions
        orphaned_transactions = db.query(Transaction).filter(
            ~Transaction.account_pk.in_(
                db.query(Account.id)
            )
        ).count()
        
        # Find orphaned holdings
        orphaned_holdings = db.query(Holding).filter(
            ~Holding.account_pk.in_(
                db.query(Account.id)
            )
        ).count()
        
        # Find orphaned investment transactions
        orphaned_inv_txns = db.query(InvestmentTransaction).filter(
            ~InvestmentTransaction.account_pk.in_(
                db.query(Account.id)
            )
        ).count()
        
        # Find orphaned recurring items
        orphaned_recurring = db.query(RecurringItem).filter(
            ~RecurringItem.account_pk.in_(
                db.query(Account.id)
            )
        ).count()
        
        print(f"\nOrphaned data found:")
        print(f"  - Balances: {orphaned_balances}")
        print(f"  - Transactions: {orphaned_transactions}")
        print(f"  - Holdings: {orphaned_holdings}")
        print(f"  - Investment Transactions: {orphaned_inv_txns}")
        print(f"  - Recurring Items: {orphaned_recurring}")
        
        total_orphaned = orphaned_balances + orphaned_transactions + orphaned_holdings + orphaned_inv_txns + orphaned_recurring
        
        if total_orphaned > 0:
            if not dry_run:
                # Delete orphaned data
                db.query(Balance).filter(
                    ~Balance.account_pk.in_(db.query(Account.id))
                ).delete()
                
                db.query(Transaction).filter(
                    ~Transaction.account_pk.in_(db.query(Account.id))
                ).delete()
                
                db.query(Holding).filter(
                    ~Holding.account_pk.in_(db.query(Account.id))
                ).delete()
                
                db.query(InvestmentTransaction).filter(
                    ~InvestmentTransaction.account_pk.in_(db.query(Account.id))
                ).delete()
                
                db.query(RecurringItem).filter(
                    ~RecurringItem.account_pk.in_(db.query(Account.id))
                ).delete()
                
                db.commit()
                print(f"\n✅ Deleted {total_orphaned} orphaned records")
            else:
                print(f"\n🔍 Would delete {total_orphaned} orphaned records")
        else:
            print(f"\n✅ No orphaned data found")
        
    except Exception as e:
        print(f"❌ Error during orphaned data cleanup: {e}")
        if not dry_run:
            db.rollback()
        raise
    finally:
        db.close()

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Clean up inactive accounts and orphaned data")
    parser.add_argument("--live", action="store_true", help="Perform actual cleanup (default is dry run)")
    parser.add_argument("--orphaned", action="store_true", help="Also clean up orphaned data")
    
    args = parser.parse_args()
    
    dry_run = not args.live
    
    print("🧹 Starting cleanup process...")
    
    # Clean up inactive accounts
    cleanup_inactive_accounts(dry_run=dry_run)
    
    # Clean up orphaned data if requested
    if args.orphaned:
        cleanup_orphaned_data(dry_run=dry_run)
    
    print("\n🎉 Cleanup process completed!")
