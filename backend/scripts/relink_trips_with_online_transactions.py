#!/usr/bin/env python3
"""
Script to re-link transactions for all existing trips using the new logic
that includes online transportation and restaurant transactions.
"""
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal
from app.models import Trip, User
from app.services.trip_detection import trip_detection_service
from uuid import UUID

def relink_all_trips():
    """Re-link transactions for all existing trips."""
    db = SessionLocal()
    
    try:
        # Get all confirmed trips
        trips = db.query(Trip).filter(Trip.is_confirmed == True).all()
        
        print(f"Found {len(trips)} confirmed trips to process")
        
        processed = 0
        errors = 0
        
        for trip in trips:
            try:
                print(f"\nProcessing trip: {trip.name or f'Trip to {trip.location}'} (ID: {trip.id})")
                print(f"  Location: {trip.location}")
                print(f"  Dates: {trip.start_date} to {trip.end_date}")
                
                # Get user for this trip
                user = db.query(User).filter(User.id == trip.user_id).first()
                if not user:
                    print(f"  ERROR: User not found for trip {trip.id}")
                    errors += 1
                    continue
                
                # Re-link transactions using the new logic
                updated_trip = trip_detection_service.relink_trip_transactions(
                    db,
                    trip.user_id,
                    trip.id
                )
                
                # Get updated transaction count
                from app.models import Transaction
                transactions = db.query(Transaction).filter(Transaction.trip_id == trip.id).all()
                total_amount = sum(abs(float(t.amount)) for t in transactions)
                
                print(f"  ✓ Successfully re-linked {len(transactions)} transactions")
                print(f"  Total amount: ${total_amount:,.2f}")
                
                processed += 1
                
            except Exception as e:
                print(f"  ERROR processing trip {trip.id}: {str(e)}")
                errors += 1
                continue
        
        print(f"\n{'='*60}")
        print(f"Summary:")
        print(f"  Total trips: {len(trips)}")
        print(f"  Successfully processed: {processed}")
        print(f"  Errors: {errors}")
        print(f"{'='*60}")
        
    except Exception as e:
        print(f"Fatal error: {str(e)}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    print("Re-linking transactions for all trips with new logic...")
    print("(Includes online transportation and restaurant transactions)")
    print("="*60)
    relink_all_trips()
