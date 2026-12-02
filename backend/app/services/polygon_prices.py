import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import aiohttp
import json

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Holding
from app.config import settings

logger = logging.getLogger(__name__)

class PolygonPriceService:
    def __init__(self):
        self.cache: Dict[str, Dict[str, Any]] = {}
        self.cache_expiry_seconds = 3600  # 1 hour cache
        self.rate_limit_delay = 12  # 12 seconds between requests (5 per minute)
        self.last_request_time = 0
        self.max_retries = 2
        
        # Cryptocurrency symbols that should use Plaid prices
        self.crypto_symbols = {
            'BTC', 'ETH', 'SHIB', 'ADA', 'DOGE', 'SOL', 'MATIC', 'AVAX', 
            'DOT', 'LINK', 'UNI', 'LTC', 'BCH', 'XRP', 'ALGO', 'ATOM'
        }
        
    async def get_stock_prices(self, symbols: List[str]) -> Dict[str, Dict[str, Any]]:
        """Fetch stock prices for a list of symbols using Polygon.io API."""
        if not settings.polygon_api_key:
            logger.warning("Polygon.io API key not configured. Using previous values only.")
            return self._get_previous_prices_only(symbols)

        if not symbols:
            return {}

        results = {}
        current_time = datetime.utcnow()

        # Filter out cryptocurrency symbols - use Plaid prices for these
        stock_symbols = [s for s in symbols if s not in self.crypto_symbols]
        crypto_symbols = [s for s in symbols if s in self.crypto_symbols]
        
        if crypto_symbols:
            logger.info(f"Using Plaid prices for crypto symbols: {crypto_symbols}")
            # For crypto symbols, return previous values (which will be Plaid prices)
            for symbol in crypto_symbols:
                previous_price = self._get_previous_price(symbol)
                if previous_price:
                    results[symbol] = previous_price
                    logger.info(f"Using Plaid price for {symbol}: ${previous_price['price']}")

        # Check cache first for stock symbols
        uncached_symbols = []
        for symbol in stock_symbols:
            if symbol in self.cache and \
               (current_time - datetime.fromisoformat(self.cache[symbol]['updated_at'])) \
               .total_seconds() < self.cache_expiry_seconds:
                results[symbol] = self.cache[symbol]
            else:
                uncached_symbols.append(symbol)
        
        if not uncached_symbols:
            return {s: self.cache.get(s, {}) for s in symbols}
        
        # Process stock symbols sequentially with delays
        for i, symbol in enumerate(uncached_symbols):
            logger.info(f"Fetching price for {symbol} ({i+1}/{len(uncached_symbols)}) from Polygon.io")
            price_data = await self._fetch_single_price(symbol)
            if price_data:
                results[symbol] = price_data
                logger.info(f"✅ {symbol}: ${price_data['price']} ({price_data.get('change_percent', 0):.2f}%)")
            else:
                # Try to get previous price as fallback
                previous_price = self._get_previous_price(symbol)
                if previous_price:
                    results[symbol] = previous_price
                    logger.info(f"Using previous price for {symbol}: ${previous_price['price']}")
                else:
                    logger.warning(f"❌ No price data available for {symbol}")
            
            # Wait before next request (5 calls per minute = 12 seconds)
            if i < len(uncached_symbols) - 1:
                logger.info(f"Waiting {self.rate_limit_delay} seconds before next request...")
                await asyncio.sleep(self.rate_limit_delay)
        
        # Update cache with new results
        self.cache.update(results)
        
        # Return all requested symbols (cached + new + crypto)
        return {s: self.cache.get(s, results.get(s, {})) for s in symbols}
    
    def _get_previous_prices_only(self, symbols: List[str]) -> Dict[str, Dict[str, Any]]:
        """Get previous prices only (no API calls)."""
        results = {}
        for symbol in symbols:
            previous_price = self._get_previous_price(symbol)
            if previous_price:
                results[symbol] = previous_price
                logger.info(f"Using previous price for {symbol}: ${previous_price['price']}")
            else:
                logger.warning(f"No previous price available for {symbol}, skipping")
        return results
    
    async def _fetch_single_price(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Fetch price for a single symbol from Polygon.io."""
        try:
            # Use Polygon.io's previous close endpoint for real-time data
            url = f"https://api.polygon.io/v2/aggs/ticker/{symbol}/prev"
            params = {
                'apikey': settings.polygon_api_key
            }
            
            headers = {
                'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
                'Accept': 'application/json',
                'Accept-Language': 'en-US,en;q=0.9',
                'Cache-Control': 'no-cache'
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, headers=headers, timeout=15) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_polygon_response(symbol, data)
                    elif response.status == 429:
                        logger.warning(f"Rate limited for {symbol} - will use previous price if available")
                        return None
                    else:
                        logger.warning(f"Polygon.io API returned status {response.status} for {symbol}")
                        return None
                        
        except Exception as e:
            logger.error(f"Error fetching {symbol} from Polygon.io: {e}")
            return None
    
    def _parse_polygon_response(self, symbol: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse Polygon.io API response."""
        try:
            if 'results' not in data or not data['results']:
                logger.warning(f"No results data found for {symbol} in Polygon.io response.")
                return None
            
            result = data['results'][0]  # Get the first result
            
            # Get current price (close price)
            current_price = result.get('c')  # close price
            if not current_price:
                logger.warning(f"Could not get current price for {symbol} from Polygon.io.")
                return None
            
            # Get previous close for change calculation
            prev_close = result.get('o')  # open price as previous close
            if not prev_close:
                prev_close = current_price  # Use current price if no previous close
            
            # Calculate change
            change = current_price - prev_close
            change_percent = (change / prev_close) * 100 if prev_close else 0
            
            # Determine market state (assume open for now)
            market_state = 'open'
            
            return {
                'price': float(current_price),
                'change': float(change),
                'change_percent': float(change_percent),
                'market_state': market_state,
                'source': 'polygon',
                'updated_at': datetime.utcnow().isoformat()
            }
        except Exception as e:
            logger.error(f"Error parsing Polygon.io response for {symbol}: {e}")
            return None
    
    def _get_previous_price(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Get the previous price for a symbol from database."""
        try:
            db = SessionLocal()
            try:
                holding = db.query(Holding).filter(
                    Holding.symbol == symbol,
                    Holding.live_price.isnot(None)
                ).order_by(Holding.live_updated.desc()).first()
                
                if holding and holding.live_price:
                    return {
                        'price': float(holding.live_price),
                        'change': float(holding.live_change) if holding.live_change else 0,
                        'change_percent': float(holding.live_change_percent) if holding.live_change_percent else 0,
                        'market_state': holding.market_state or 'open',
                        'source': 'previous_value',
                        'updated_at': holding.live_updated.isoformat() if holding.live_updated else datetime.utcnow().isoformat()
                    }
                return None
            finally:
                db.close()
        except Exception as e:
            logger.warning(f"Error getting previous price for {symbol}: {e}")
            return None

polygon_price_service = PolygonPriceService()
