"""Smart sync service that adapts to portfolio size and rate limits."""
import requests
import json
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timedelta
import logging
import time

logger = logging.getLogger(__name__)


class SmartSyncService:
    """Service that intelligently syncs prices based on portfolio size."""
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        })
        self.rate_limit = 60  # calls per minute
        self.sync_history = {}  # Track sync timing
    
    def get_sync_strategy(self, total_stocks: int) -> Dict[str, Any]:
        """
        Calculate optimal sync strategy based on portfolio size.
        
        Returns:
        - sync_frequency: How often to sync (seconds)
        - batch_size: How many stocks per batch
        - batches_per_minute: How many batches to run
        - total_time: Total time to sync all stocks
        """
        if total_stocks <= self.rate_limit:
            # Less than 60 stocks: sync once per minute
            return {
                'strategy': 'single_batch',
                'sync_frequency': 60,  # seconds
                'batch_size': total_stocks,
                'batches_per_minute': 1,
                'total_time': 60,  # seconds
                'description': f'Sync all {total_stocks} stocks every 60 seconds'
            }
        else:
            # More than 60 stocks: spread across multiple minutes
            batches_needed = (total_stocks + self.rate_limit - 1) // self.rate_limit  # Ceiling division
            batch_size = self.rate_limit
            sync_frequency = 60  # Still sync every minute, but different batches
            
            return {
                'strategy': 'multi_batch',
                'sync_frequency': 60,  # seconds
                'batch_size': batch_size,
                'batches_needed': batches_needed,
                'batches_per_minute': 1,
                'total_time': batches_needed * 60,  # seconds
                'description': f'Sync {total_stocks} stocks in {batches_needed} batches over {batches_needed} minutes'
            }
    
    def get_stock_batches(self, stocks: List[str], batch_size: int = 60) -> List[List[str]]:
        """
        Split stocks into batches for rate-limited syncing.
        
        Args:
            stocks: List of stock symbols
            batch_size: Maximum stocks per batch (default: 60)
            
        Returns:
            List of batches, each containing up to batch_size stocks
        """
        batches = []
        for i in range(0, len(stocks), batch_size):
            batch = stocks[i:i + batch_size]
            batches.append(batch)
        return batches
    
    def sync_stock_batch(self, stocks: List[str]) -> Dict[str, Dict[str, Any]]:
        """
        Sync a batch of stocks (up to 60 stocks).
        """
        if not stocks:
            return {}
        
        logger.info(f"Syncing batch of {len(stocks)} stocks: {stocks[:5]}{'...' if len(stocks) > 5 else ''}")
        
        prices = {}
        
        # Try to get prices for each stock in the batch
        for symbol in stocks:
            try:
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
                
                response = self.session.get(url, timeout=10)
                response.raise_for_status()
                
                data = response.json()
                
                if 'chart' in data and 'result' in data['chart']:
                    result = data['chart']['result'][0]
                    meta = result.get('meta', {})
                    
                    current_price = meta.get('regularMarketPrice')
                    previous_close = meta.get('previousClose')
                    
                    # Calculate change
                    change = None
                    change_percent = None
                    if current_price and previous_close:
                        change = current_price - previous_close
                        change_percent = (change / previous_close) * 100
                    
                    prices[symbol] = {
                        'price': float(current_price) if current_price else None,
                        'previous_close': float(previous_close) if previous_close else None,
                        'change': float(change) if change else None,
                        'change_percent': float(change_percent) if change_percent else None,
                        'market_state': 'OPEN' if meta.get('marketState') == 'REGULAR' else 'CLOSED',
                        'currency': 'USD',
                        'last_updated': datetime.utcnow().isoformat(),
                        'source': 'yahoo_smart_sync',
                        'volume': meta.get('regularMarketVolume', 0),
                        'high': meta.get('regularMarketDayHigh'),
                        'low': meta.get('regularMarketDayLow')
                    }
                else:
                    prices[symbol] = {
                        'price': None,
                        'error': 'No data available',
                        'source': 'yahoo_smart_sync'
                    }
                    
            except Exception as e:
                logger.warning(f"Failed to get price for {symbol}: {e}")
                prices[symbol] = {
                    'price': None,
                    'error': str(e),
                    'source': 'yahoo_smart_sync'
                }
            
            # Add small delay between requests to avoid rate limits
            time.sleep(0.1)
        
        return prices
    
    def get_sync_schedule(self, holdings: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Get the optimal sync schedule for a portfolio.
        
        Args:
            holdings: List of holding dictionaries with 'symbol' key
            
        Returns:
            Dictionary with sync strategy and schedule
        """
        # Extract unique symbols
        symbols = list(set([h.get('symbol') for h in holdings if h.get('symbol')]))
        valid_symbols = [s for s in symbols if s and s != 'None' and s != 'CUR:USD']
        
        total_stocks = len(valid_symbols)
        
        # Get sync strategy
        strategy = self.get_sync_strategy(total_stocks)
        
        # Create batches
        batches = self.get_stock_batches(valid_symbols, strategy['batch_size'])
        
        # Create schedule
        schedule = {
            'total_stocks': total_stocks,
            'strategy': strategy,
            'batches': batches,
            'batch_count': len(batches),
            'next_sync': datetime.utcnow() + timedelta(seconds=strategy['sync_frequency']),
            'estimated_completion': datetime.utcnow() + timedelta(seconds=strategy['total_time'])
        }
        
        return schedule
    
    def execute_sync_cycle(self, holdings: List[Dict[str, Any]], 
                          current_batch: int = 0) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """
        Execute one sync cycle (one batch of stocks).
        
        Args:
            holdings: List of holding dictionaries
            current_batch: Which batch to sync (0-based index)
            
        Returns:
            Tuple of (prices_dict, sync_info)
        """
        # Get sync schedule
        schedule = self.get_sync_schedule(holdings)
        
        if current_batch >= len(schedule['batches']):
            return {}, {'error': 'Batch index out of range'}
        
        # Get current batch
        current_stocks = schedule['batches'][current_batch]
        
        # Sync this batch
        prices = self.sync_stock_batch(current_stocks)
        
        # Prepare sync info
        sync_info = {
            'current_batch': current_batch + 1,
            'total_batches': len(schedule['batches']),
            'stocks_in_batch': len(current_stocks),
            'successful_prices': len([p for p in prices.values() if p.get('price')]),
            'failed_prices': len([p for p in prices.values() if not p.get('price')]),
            'next_batch_time': datetime.utcnow() + timedelta(seconds=60),
            'strategy': schedule['strategy']['description']
        }
        
        return prices, sync_info
    
    def get_sync_status(self, holdings: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Get current sync status and recommendations.
        """
        schedule = self.get_sync_schedule(holdings)
        
        return {
            'portfolio_size': schedule['total_stocks'],
            'sync_strategy': schedule['strategy']['description'],
            'batch_count': schedule['batch_count'],
            'sync_frequency': f"{schedule['strategy']['sync_frequency']} seconds",
            'estimated_completion': schedule['estimated_completion'].isoformat(),
            'recommendations': self._get_recommendations(schedule)
        }
    
    def _get_recommendations(self, schedule: Dict[str, Any]) -> List[str]:
        """Get recommendations based on portfolio size."""
        total_stocks = schedule['total_stocks']
        strategy = schedule['strategy']['strategy']
        
        recommendations = []
        
        if strategy == 'single_batch':
            recommendations.extend([
                "✅ Portfolio size is optimal for real-time updates",
                "✅ Can sync all stocks every 60 seconds",
                "✅ No rate limit issues",
                "✅ Consider caching for better performance"
            ])
        else:
            recommendations.extend([
                f"⚠️ Large portfolio ({total_stocks} stocks) requires batching",
                f"📊 Will sync in {schedule['batch_count']} batches over {schedule['batch_count']} minutes",
                "💡 Consider using professional APIs for better performance",
                "🔄 Each batch updates every 60 seconds"
            ])
        
        return recommendations


# Global instance
smart_sync_service = SmartSyncService()
