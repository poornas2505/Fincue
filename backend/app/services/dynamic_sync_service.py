"""Dynamic sync service that automatically detects and includes new holdings."""
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Set
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import User, Holding, Account, Item
from app.services.smart_sync_service import smart_sync_service

logger = logging.getLogger(__name__)


class DynamicSyncService:
    """Service that dynamically updates sync lists when new accounts/holdings are added."""
    
    def __init__(self):
        self.sync_cache = {}  # Cache of user sync data
        self.last_sync_time = {}  # Track when each user was last synced
        self.holdings_cache = {}  # Cache of known holdings per user
        self.new_holdings_detected = {}  # Track newly detected holdings
    
    def get_user_holdings(self, user_id: str, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """
        Get all holdings for a user, with caching and new holdings detection.
        
        Args:
            user_id: User ID to get holdings for
            force_refresh: Force refresh from database
            
        Returns:
            List of holding dictionaries
        """
        # Check cache first
        if not force_refresh and user_id in self.holdings_cache:
            cache_time = self.last_sync_time.get(user_id)
            if cache_time and (datetime.utcnow() - cache_time).seconds < 300:  # 5 minute cache
                logger.info(f"Using cached holdings for user {user_id}")
                return self.holdings_cache[user_id]
        
        # Fetch from database
        db = SessionLocal()
        try:
            holdings = db.query(Holding).join(Account).join(Item).filter(
                Item.user_id == user_id,
                Account.type == 'investment',
                Account.is_active == True
            ).all()
            
            # Convert to expected format
            holdings_data = []
            for holding in holdings:
                holdings_data.append({
                    'symbol': holding.symbol,
                    'quantity': float(holding.quantity) if holding.quantity else 0,
                    'price': float(holding.price) if holding.price else 0,
                    'value': float(holding.value) if holding.value else 0,
                    'account_name': holding.account.name,
                    'account_id': str(holding.account.id),
                    'as_of': holding.as_of
                })
            
            # Detect new holdings
            if user_id in self.holdings_cache:
                old_symbols = set(h['symbol'] for h in self.holdings_cache[user_id])
                new_symbols = set(h['symbol'] for h in holdings_data)
                new_holdings = new_symbols - old_symbols
                
                if new_holdings:
                    logger.info(f"New holdings detected for user {user_id}: {new_holdings}")
                    self.new_holdings_detected[user_id] = new_holdings
                    
                    # Update sync strategy for new holdings
                    self._update_sync_strategy(user_id, holdings_data)
            
            # Update cache
            self.holdings_cache[user_id] = holdings_data
            self.last_sync_time[user_id] = datetime.utcnow()
            
            return holdings_data
            
        finally:
            db.close()
    
    def _update_sync_strategy(self, user_id: str, holdings_data: List[Dict[str, Any]]):
        """Update sync strategy when new holdings are detected."""
        # Get current sync strategy
        current_strategy = smart_sync_service.get_sync_strategy(len(holdings_data))
        
        # Update cache
        self.sync_cache[user_id] = {
            'strategy': current_strategy,
            'holdings_count': len(holdings_data),
            'last_updated': datetime.utcnow(),
            'new_holdings': self.new_holdings_detected.get(user_id, set())
        }
        
        logger.info(f"Updated sync strategy for user {user_id}: {current_strategy['description']}")
    
    def get_dynamic_sync_status(self, user_id: str) -> Dict[str, Any]:
        """
        Get dynamic sync status for a user, including new holdings detection.
        
        Args:
            user_id: User ID to get status for
            
        Returns:
            Dictionary with sync status and new holdings info
        """
        # Get current holdings
        holdings_data = self.get_user_holdings(user_id)
        
        if not holdings_data:
            return {
                'user_id': user_id,
                'error': 'No investment holdings found',
                'holdings_count': 0
            }
        
        # Get sync strategy
        sync_strategy = smart_sync_service.get_sync_strategy(len(holdings_data))
        
        # Check for new holdings
        new_holdings = self.new_holdings_detected.get(user_id, set())
        has_new_holdings = len(new_holdings) > 0
        
        # Get sync schedule
        sync_schedule = smart_sync_service.get_sync_schedule(holdings_data)
        
        return {
            'user_id': user_id,
            'holdings_count': len(holdings_data),
            'sync_strategy': sync_strategy['description'],
            'batch_count': sync_schedule['batch_count'],
            'sync_frequency': f"{sync_strategy['sync_frequency']} seconds",
            'has_new_holdings': has_new_holdings,
            'new_holdings': list(new_holdings) if new_holdings else [],
            'last_sync': self.last_sync_time.get(user_id),
            'recommendations': self._get_dynamic_recommendations(holdings_data, new_holdings)
        }
    
    def _get_dynamic_recommendations(self, holdings_data: List[Dict[str, Any]], new_holdings: Set[str]) -> List[str]:
        """Get recommendations based on current holdings and new holdings."""
        recommendations = []
        
        holdings_count = len(holdings_data)
        new_count = len(new_holdings)
        
        if new_count > 0:
            recommendations.append(f"🆕 {new_count} new holdings detected and added to sync")
            recommendations.append("🔄 Sync strategy automatically updated")
            recommendations.append("⏱️ New holdings will be included in next sync cycle")
        
        if holdings_count <= 60:
            recommendations.extend([
                "✅ Portfolio size is optimal for real-time updates",
                "✅ All holdings will be synced every 60 seconds",
                "✅ No rate limit issues"
            ])
        else:
            recommendations.extend([
                f"⚠️ Large portfolio ({holdings_count} stocks) requires batching",
                f"📊 Will sync in multiple batches over time",
                "💡 Consider using professional APIs for better performance"
            ])
        
        return recommendations
    
    def execute_dynamic_sync(self, user_id: str, current_batch: int = 0) -> Dict[str, Any]:
        """
        Execute dynamic sync for a user, automatically including new holdings.
        
        Args:
            user_id: User ID to sync
            current_batch: Which batch to sync (0-based index)
            
        Returns:
            Dictionary with sync results
        """
        # Get current holdings (with new holdings detection)
        holdings_data = self.get_user_holdings(user_id, force_refresh=True)
        
        if not holdings_data:
            return {
                'error': 'No investment holdings found',
                'success': False
            }
        
        # Execute sync
        prices, sync_info = smart_sync_service.execute_sync_cycle(holdings_data, current_batch)
        
        # Check for new holdings
        new_holdings = self.new_holdings_detected.get(user_id, set())
        
        # Prepare result
        result = {
            'success': True,
            'user_id': user_id,
            'holdings_synced': len(holdings_data),
            'prices_updated': sync_info['successful_prices'],
            'prices_failed': sync_info['failed_prices'],
            'current_batch': sync_info['current_batch'],
            'total_batches': sync_info['total_batches'],
            'has_new_holdings': len(new_holdings) > 0,
            'new_holdings': list(new_holdings) if new_holdings else [],
            'sync_strategy': sync_info['strategy'],
            'next_batch_time': sync_info['next_batch_time']
        }
        
        # Clear new holdings detection after sync
        if new_holdings:
            self.new_holdings_detected[user_id] = set()
            logger.info(f"Cleared new holdings detection for user {user_id}")
        
        return result
    
    def get_all_users_sync_status(self) -> Dict[str, Any]:
        """Get sync status for all users."""
        db = SessionLocal()
        try:
            users = db.query(User).all()
            
            all_status = {
                'total_users': len(users),
                'users_with_holdings': 0,
                'users_with_new_holdings': 0,
                'total_holdings': 0,
                'user_status': []
            }
            
            for user in users:
                user_status = self.get_dynamic_sync_status(str(user.id))
                all_status['user_status'].append(user_status)
                
                if user_status.get('holdings_count', 0) > 0:
                    all_status['users_with_holdings'] += 1
                    all_status['total_holdings'] += user_status['holdings_count']
                
                if user_status.get('has_new_holdings', False):
                    all_status['users_with_new_holdings'] += 1
            
            return all_status
            
        finally:
            db.close()
    
    def force_refresh_user_holdings(self, user_id: str) -> Dict[str, Any]:
        """Force refresh holdings for a user (useful when new accounts are added)."""
        # Clear cache for this user
        if user_id in self.holdings_cache:
            del self.holdings_cache[user_id]
        if user_id in self.last_sync_time:
            del self.last_sync_time[user_id]
        
        # Get fresh holdings
        holdings_data = self.get_user_holdings(user_id, force_refresh=True)
        
        return {
            'user_id': user_id,
            'holdings_count': len(holdings_data),
            'holdings': holdings_data,
            'refreshed': True,
            'timestamp': datetime.utcnow().isoformat()
        }


# Global instance
dynamic_sync_service = DynamicSyncService()
