"""Background sync service for continuous price updates."""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import User, Holding, Account, Item
from app.services.smart_sync_service import smart_sync_service

logger = logging.getLogger(__name__)


class BackgroundSyncService:
    """Service for running background price sync jobs."""
    
    def __init__(self):
        self.is_running = False
        self.current_batch = 0
        self.sync_cycle = 0
        self.last_sync_time = None
        self.sync_stats = {
            'total_syncs': 0,
            'successful_syncs': 0,
            'failed_syncs': 0,
            'last_sync': None,
            'next_sync': None
        }
    
    async def start_sync_service(self, user_id: str = None):
        """
        Start the background sync service.
        
        Args:
            user_id: Specific user to sync (None for all users)
        """
        if self.is_running:
            logger.warning("Background sync service is already running")
            return
        
        self.is_running = True
        logger.info("Starting background sync service")
        
        try:
            while self.is_running:
                await self._run_sync_cycle(user_id)
                await asyncio.sleep(60)  # Wait 60 seconds
        except Exception as e:
            logger.error(f"Background sync service error: {e}")
            self.sync_stats['failed_syncs'] += 1
        finally:
            self.is_running = False
            logger.info("Background sync service stopped")
    
    async def stop_sync_service(self):
        """Stop the background sync service."""
        self.is_running = False
        logger.info("Stopping background sync service")
    
    async def _run_sync_cycle(self, user_id: str = None):
        """Run one sync cycle for all users or specific user."""
        try:
            db = SessionLocal()
            
            if user_id:
                # Sync specific user
                await self._sync_user_portfolio(db, user_id)
            else:
                # Sync all users
                users = db.query(User).all()
                for user in users:
                    await self._sync_user_portfolio(db, str(user.id))
            
            db.close()
            
        except Exception as e:
            logger.error(f"Sync cycle error: {e}")
            self.sync_stats['failed_syncs'] += 1
    
    async def _sync_user_portfolio(self, db: Session, user_id: str):
        """Sync portfolio for a specific user."""
        try:
            # Get user's holdings
            holdings = db.query(Holding).join(Account).join(Item).filter(
                Item.user_id == user_id,
                Account.type == 'investment',
                Account.is_active == True
            ).all()
            
            if not holdings:
                return
            
            # Convert to expected format
            holdings_data = []
            for holding in holdings:
                holdings_data.append({
                    'symbol': holding.symbol,
                    'quantity': float(holding.quantity) if holding.quantity else 0,
                    'price': float(holding.price) if holding.price else 0,
                    'value': float(holding.value) if holding.value else 0
                })
            
            # Get sync schedule
            schedule = smart_sync_service.get_sync_schedule(holdings_data)
            
            # Execute current batch
            if schedule['batches']:
                current_batch = self.current_batch % len(schedule['batches'])
                prices, sync_info = smart_sync_service.execute_sync_cycle(
                    holdings_data, current_batch
                )
                
                # Update stats
                self.sync_stats['total_syncs'] += 1
                self.sync_stats['successful_syncs'] += 1
                self.sync_stats['last_sync'] = datetime.utcnow().isoformat()
                self.sync_stats['next_sync'] = (datetime.utcnow() + timedelta(seconds=60)).isoformat()
                
                logger.info(f"Synced batch {current_batch + 1}/{len(schedule['batches'])} for user {user_id}")
                logger.info(f"Successfully updated {sync_info['successful_prices']} prices")
                
                # Move to next batch
                self.current_batch += 1
                
                # Reset cycle if we've completed all batches
                if self.current_batch >= len(schedule['batches']):
                    self.current_batch = 0
                    self.sync_cycle += 1
                    logger.info(f"Completed sync cycle {self.sync_cycle}")
            
        except Exception as e:
            logger.error(f"Error syncing user {user_id}: {e}")
            self.sync_stats['failed_syncs'] += 1
    
    def get_sync_status(self) -> Dict[str, Any]:
        """Get current sync service status."""
        return {
            'is_running': self.is_running,
            'current_batch': self.current_batch,
            'sync_cycle': self.sync_cycle,
            'last_sync_time': self.last_sync_time.isoformat() if self.last_sync_time else None,
            'stats': self.sync_stats
        }
    
    def get_user_sync_status(self, user_id: str) -> Dict[str, Any]:
        """Get sync status for a specific user."""
        try:
            db = SessionLocal()
            
            # Get user's holdings
            holdings = db.query(Holding).join(Account).join(Item).filter(
                Item.user_id == user_id,
                Account.type == 'investment',
                Account.is_active == True
            ).all()
            
            if not holdings:
                return {'error': 'No investment holdings found'}
            
            # Convert to expected format
            holdings_data = []
            for holding in holdings:
                holdings_data.append({
                    'symbol': holding.symbol,
                    'quantity': float(holding.quantity) if holding.quantity else 0,
                    'price': float(holding.price) if holding.price else 0,
                    'value': float(holding.value) if holding.value else 0
                })
            
            # Get sync status
            sync_status = smart_sync_service.get_sync_status(holdings_data)
            
            db.close()
            
            return {
                'user_id': user_id,
                'portfolio_size': sync_status['portfolio_size'],
                'sync_strategy': sync_status['sync_strategy'],
                'batch_count': sync_status['batch_count'],
                'sync_frequency': sync_status['sync_frequency'],
                'recommendations': sync_status['recommendations']
            }
            
        except Exception as e:
            logger.error(f"Error getting sync status for user {user_id}: {e}")
            return {'error': str(e)}
    
    def force_sync_user(self, user_id: str) -> Dict[str, Any]:
        """Force an immediate sync for a specific user."""
        try:
            db = SessionLocal()
            
            # Get user's holdings
            holdings = db.query(Holding).join(Account).join(Item).filter(
                Item.user_id == user_id,
                Account.type == 'investment',
                Account.is_active == True
            ).all()
            
            if not holdings:
                return {'error': 'No investment holdings found'}
            
            # Convert to expected format
            holdings_data = []
            for holding in holdings:
                holdings_data.append({
                    'symbol': holding.symbol,
                    'quantity': float(holding.quantity) if holding.quantity else 0,
                    'price': float(holding.price) if holding.price else 0,
                    'value': float(holding.value) if holding.value else 0
                })
            
            # Execute sync
            prices, sync_info = smart_sync_service.execute_sync_cycle(holdings_data, 0)
            
            db.close()
            
            return {
                'success': True,
                'prices_updated': sync_info['successful_prices'],
                'prices_failed': sync_info['failed_prices'],
                'sync_info': sync_info
            }
            
        except Exception as e:
            logger.error(f"Error forcing sync for user {user_id}: {e}")
            return {'error': str(e)}


# Global instance
background_sync_service = BackgroundSyncService()
