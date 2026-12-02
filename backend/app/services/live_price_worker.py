"""Live price worker service for continuous background updates."""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import User, Holding, Account, Item
from app.services.polygon_prices import polygon_price_service

logger = logging.getLogger(__name__)


class LivePriceWorker:
    """Background worker for continuous live price updates."""
    
    def __init__(self):
        self.is_running = False
        self.sync_cycles = {}
        self.last_sync_times = {}
        self.sync_stats = {
            'total_cycles': 0,
            'successful_cycles': 0,
            'failed_cycles': 0,
            'last_cycle': None,
            'next_cycle': None
        }
    
    async def start_worker(self):
        """Start the live price worker."""
        if self.is_running:
            logger.warning("Live price worker is already running")
            return
        
        self.is_running = True
        logger.info("🚀 Starting live price worker")
        
        try:
            while self.is_running:
                await self._run_sync_cycle()
                await asyncio.sleep(60)  # Wait 1 minute between cycles (5 stocks per minute)
        except Exception as e:
            logger.error(f"Live price worker error: {e}")
            self.sync_stats['failed_cycles'] += 1
        finally:
            self.is_running = False
            logger.info("🛑 Live price worker stopped")
    
    async def stop_worker(self):
        """Stop the live price worker."""
        self.is_running = False
        logger.info("🛑 Stopping live price worker")
    
    async def _run_sync_cycle(self):
        """Run one sync cycle for all users."""
        try:
            logger.info("🔄 Starting sync cycle")
            self.sync_stats['total_cycles'] += 1
            self.sync_stats['last_cycle'] = datetime.utcnow().isoformat()
            self.sync_stats['next_cycle'] = (datetime.utcnow() + timedelta(seconds=60)).isoformat()
            
            db = SessionLocal()
            try:
                # Get all users
                users = db.query(User).all()
                logger.info(f"📊 Syncing {len(users)} users")
                
                for user in users:
                    await self._sync_user_portfolio(db, str(user.id))
                
                self.sync_stats['successful_cycles'] += 1
                logger.info(f"✅ Sync cycle completed successfully")
                
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"Sync cycle error: {e}")
            self.sync_stats['failed_cycles'] += 1
    
    async def _sync_user_portfolio(self, db: Session, user_id: str):
        """Sync portfolio for a specific user - 5 stocks per minute."""
        try:
            # Get user's holdings
            holdings = db.query(Holding).join(Account).join(Item).filter(
                Item.user_id == user_id,
                Account.type == 'investment',
                Account.is_active == True
            ).all()
            
            if not holdings:
                return
            
            # Process 5 stocks per cycle (5 calls per minute with Polygon.io)
            current_time = datetime.utcnow()
            cycle_key = f"{user_id}_cycle"
            
            if cycle_key not in self.sync_cycles:
                self.sync_cycles[cycle_key] = {'last_index': -1, 'last_update': current_time}
            
            cycle_info = self.sync_cycles[cycle_key]
            last_index = cycle_info.get('last_index', -1)
            
            # Get next 5 stocks in rotation (skip crypto symbols)
            crypto_symbols = {'BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
                             'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'}
            stocks_to_update = []
            attempts = 0
            max_attempts = len(holdings) * 2  # Prevent infinite loop
            
            while len(stocks_to_update) < 5 and attempts < max_attempts:
                next_index = (last_index + 1 + attempts) % len(holdings)
                holding = holdings[next_index]
                if holding.symbol and holding.symbol not in crypto_symbols:
                    stocks_to_update.append(holding)
                attempts += 1
            
            if not stocks_to_update:
                logger.warning(f"No valid holdings with symbols for user {user_id}")
                return
            
            # Update 5 stocks at a time
            symbols = [h.symbol for h in stocks_to_update]
            live_prices = await polygon_price_service.get_stock_prices(symbols)
            
            # Store live prices in database
            await self._store_live_prices(db, stocks_to_update, live_prices)
            
            # Update cycle info (advance by actual attempts made)
            cycle_info['last_index'] = (last_index + attempts) % len(holdings)
            cycle_info['last_update'] = current_time
            
            # Update user sync info
            updated_count = len([p for p in live_prices.values() if p.get('price')])
            failed_count = len(stocks_to_update) - updated_count
            
            self.sync_cycles[user_id] = {
                'last_sync': current_time.isoformat(),
                'stocks_updated': len(stocks_to_update),
                'prices_updated': updated_count,
                'prices_failed': failed_count,
                'next_batch_start': cycle_info['last_index'] + 1
            }
            
            logger.info(f"✅ Updated {len(stocks_to_update)} stocks for user {user_id} ({updated_count} successful, {failed_count} failed)")
            
        except Exception as e:
            logger.error(f"Error syncing user {user_id}: {e}")
    
    async def _store_live_prices(self, db: Session, holdings: List[Holding], live_prices: Dict[str, Dict[str, Any]]):
        """Store live prices in database."""
        try:
            updated_count = 0
            for holding in holdings:
                symbol = holding.symbol
                if symbol and symbol in live_prices:
                    price_data = live_prices[symbol]
                    
                    # Update holding with live price data
                    if price_data.get('price'):
                        holding.live_price = float(price_data['price'])
                        holding.live_change = price_data.get('change', 0)
                        holding.live_change_percent = price_data.get('change_percent', 0)
                        holding.live_updated = datetime.utcnow()
                        holding.market_state = price_data.get('market_state', 'open')
                        holding.price_source = price_data.get('source', 'polygon')
                        
                        # Calculate live value
                        if holding.quantity and price_data.get('price'):
                            holding.live_value = float(holding.quantity) * float(price_data['price'])
                        
                        updated_count += 1
            
            db.commit()
            logger.info(f"💾 Stored live prices for {updated_count} holdings using Polygon.io")
            
        except Exception as e:
            logger.error(f"Error storing live prices: {e}")
            db.rollback()
    
    def get_worker_status(self) -> Dict[str, Any]:
        """Get worker status."""
        return {
            'is_running': self.is_running,
            'sync_stats': self.sync_stats,
            'user_cycles': self.sync_cycles,
            'last_sync_times': self.last_sync_times
        }
    
    def get_user_sync_status(self, user_id: str) -> Dict[str, Any]:
        """Get sync status for a specific user."""
        if user_id in self.sync_cycles:
            return {
                'user_id': user_id,
                'last_sync': self.sync_cycles[user_id]['last_sync'],
                'holdings_synced': self.sync_cycles[user_id]['holdings_synced'],
                'prices_updated': self.sync_cycles[user_id]['prices_updated'],
                'prices_failed': self.sync_cycles[user_id]['prices_failed'],
                'next_sync': (datetime.utcnow() + timedelta(seconds=60)).isoformat()
            }
        else:
            return {
                'user_id': user_id,
                'status': 'No sync data available',
                'next_sync': (datetime.utcnow() + timedelta(seconds=60)).isoformat()
            }


# Global instance
live_price_worker = LivePriceWorker()
