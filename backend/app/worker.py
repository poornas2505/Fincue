"""Celery worker for async tasks."""
from celery import Celery
from celery.schedules import crontab
from app.config import settings

celery_app = Celery(
    'beewise',
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend
)

celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    task_track_started=True,
    task_time_limit=300,  # 5 minutes
    task_soft_time_limit=240,  # 4 minutes
    beat_schedule={
        'periodic-sync-all-items': {
            'task': 'periodic_sync_all_items_task',
            'schedule': crontab(minute=0, hour='*/2'),  # Every 2 hours
        },
    },
)


@celery_app.task(name='sync_transactions_task', time_limit=1800, soft_time_limit=1500)  # 30 min hard limit, 25 min soft limit
def sync_transactions_task(item_id: str, backfill_days: int = 90):
    """Async task to sync transactions."""
    from app.database import SessionLocal
    from app.services.transaction_sync import transaction_sync_service
    from uuid import UUID
    
    db = SessionLocal()
    try:
        # Convert string to UUID
        item_uuid = UUID(item_id) if isinstance(item_id, str) else item_id
        result = transaction_sync_service.sync_transactions(
            db, item_uuid, backfill_days
        )
        return result
    finally:
        db.close()


@celery_app.task(name='sync_investments_task')
def sync_investments_task(item_id: str, force_refresh: bool = False):
    """Async task to sync investments."""
    from app.database import SessionLocal
    from app.services.investment_sync import investment_sync_service
    from uuid import UUID
    
    db = SessionLocal()
    try:
        # Convert string to UUID
        item_uuid = UUID(item_id) if isinstance(item_id, str) else item_id
        result = investment_sync_service.sync_investments(
            db, item_uuid, force_refresh
        )
        return result
    finally:
        db.close()


@celery_app.task(name='periodic_sync_all_items_task')
def periodic_sync_all_items_task():
    """Periodic task to sync all active items automatically."""
    from app.database import SessionLocal
    from app.models import Item
    
    db = SessionLocal()
    try:
        # Get all active items
        active_items = db.query(Item).filter(Item.status == 'active').all()
        
        synced_count = 0
        for item in active_items:
            try:
                # Sync transactions (light sync, last 7 days)
                sync_transactions_task.delay(str(item.id), backfill_days=7)
                # Sync investments
                sync_investments_task.delay(str(item.id), force_refresh=False)
                synced_count += 1
            except Exception as e:
                print(f"Failed to enqueue sync for item {item.id}: {e}")
        
        return {'synced_items': synced_count, 'total_items': len(active_items)}
    finally:
        db.close()

