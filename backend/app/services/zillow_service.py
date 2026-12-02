"""Zillow API service for real estate data."""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import aiohttp
import json

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Property
from app.config import settings

logger = logging.getLogger(__name__)


class ZillowService:
    """Service for fetching real estate data from Zillow API."""
    
    def __init__(self):
        self.base_url = "https://zillow-com1.p.rapidapi.com"
        self.cache_duration = 24 * 60 * 60  # 24 hours
        self.rate_limit_delay = 1  # 1 second between requests
        
    async def search_property(self, address: str, city: str = None, state: str = None, zip_code: str = None) -> Optional[Dict[str, Any]]:
        """Search for a property using address."""
        if not settings.zillow_api_key:
            logger.warning("Zillow API key not configured")
            return None
            
        try:
            # Build search parameters for RapidAPI
            # Combine address components into location parameter
            location_parts = [address]
            if city:
                location_parts.append(city)
            if state:
                location_parts.append(state)
            if zip_code:
                location_parts.append(zip_code)
            
            params = {
                'location': ', '.join(location_parts)
            }
                
            url = f"{self.base_url}/propertyExtendedSearch"
            
            headers = {
                'x-rapidapi-host': 'zillow-com1.p.rapidapi.com',
                'x-rapidapi-key': settings.zillow_api_key
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, headers=headers, timeout=30) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_rapidapi_property_data(data)
                    elif response.status == 403:
                        logger.error("Zillow API: Not subscribed to this API. Please subscribe to the Zillow API on RapidAPI.")
                        return None
                    elif response.status == 429:
                        logger.warning("Zillow API: Rate limit exceeded")
                        return None
                    else:
                        logger.warning(f"Zillow API returned status {response.status}")
                        return None
                        
        except Exception as e:
            logger.error(f"Error fetching property data from Zillow: {e}")
            return None
    
    async def get_property_details(self, zillow_id: str) -> Optional[Dict[str, Any]]:
        """Get detailed property information by Zillow ID."""
        if not settings.zillow_api_key:
            logger.warning("Zillow API key not configured")
            return None
            
        try:
            params = {
                'zpid': zillow_id
            }
            
            url = f"{self.base_url}/property"
            
            headers = {
                'x-rapidapi-host': 'zillow-com1.p.rapidapi.com',
                'x-rapidapi-key': settings.zillow_api_key
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, headers=headers, timeout=30) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_rapidapi_property_data(data)
                    elif response.status == 403:
                        logger.error("Zillow API: Not subscribed to this API. Please subscribe to the Zillow API on RapidAPI.")
                        return None
                    elif response.status == 429:
                        logger.warning("Zillow API: Rate limit exceeded")
                        return None
                    else:
                        logger.warning(f"Zillow API returned status {response.status} for property {zillow_id}")
                        return None
                        
        except Exception as e:
            logger.error(f"Error fetching property details from Zillow: {e}")
            return None
    
    def _parse_rapidapi_property_data(self, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Parse RapidAPI Zillow response."""
        try:
            # Check for direct property data (from property endpoint) - prioritize this
            if 'streetAddress' in data:
                result = {
                    'zillow_id': str(data.get('zpid', '')),
                    'address': data.get('streetAddress', ''),
                    'city': data.get('city', ''),
                    'state': data.get('state', ''),
                    'zip_code': data.get('zipcode', ''),
                    'current_value': data.get('zestimate'),
                    'rent_estimate': data.get('rentZestimate'),
                    'property_type': data.get('homeType'),
                    'bedrooms': data.get('bedrooms'),
                    'bathrooms': data.get('bathrooms'),
                    'square_feet': data.get('livingArea'),
                    'lot_size': data.get('lotAreaValue'),
                    'year_built': data.get('yearBuilt'),
                    'last_sold_date': data.get('dateSold'),
                    'last_sold_price': data.get('price'),
                    'price_history': data.get('priceHistory', []),
                    'zillow_url': f"https://www.zillow.com{data.get('url', '')}",
                    'last_updated': datetime.utcnow().isoformat()
                }
                
                # Extract actual last sold price from price history
                price_history = data.get('priceHistory', [])
                if price_history:
                    # Find the most recent "Sold" event
                    sold_events = [entry for entry in price_history if entry.get('event') == 'Sold']
                    if sold_events:
                        # Sort by date to get the most recent
                        sold_events.sort(key=lambda x: x.get('date', ''), reverse=True)
                        last_sale = sold_events[0]
                        result['last_sold_date'] = last_sale.get('date')
                        result['last_sold_price'] = last_sale.get('price')
                        print(f"🔍 Corrected last sold price: {last_sale.get('date')} - ${last_sale.get('price', 0):,.2f}")
                
                return result
            
            # Check for props array (alternative format)
            if 'props' in data and data['props']:
                props = data['props']
                if props and len(props) > 0:
                    property_data = props[0]  # Get first result
                    
                    return {
                        'zillow_id': property_data.get('zpid'),
                        'address': property_data.get('address'),
                        'city': property_data.get('city'),
                        'state': property_data.get('state'),
                        'zip_code': property_data.get('zipcode'),
                        'current_value': property_data.get('price'),
                        'rent_estimate': property_data.get('rentZestimate'),
                        'property_type': property_data.get('homeType'),
                        'bedrooms': property_data.get('bedrooms'),
                        'bathrooms': property_data.get('bathrooms'),
                        'square_feet': property_data.get('livingArea'),
                        'lot_size': property_data.get('lotAreaValue'),
                        'year_built': property_data.get('yearBuilt'),
                        'last_sold_date': property_data.get('lastSoldDate'),
                        'last_sold_price': property_data.get('lastSoldPrice'),
                        'zillow_url': property_data.get('homeDetailsURL'),
                        'last_updated': datetime.utcnow().isoformat()
                    }
            
            # Check if we have a zpid (property ID) - this means we found a property
            if 'zpid' in data and data['zpid']:
                # We have a property ID, now we need to get the details
                # For now, return basic info with the zpid
                return {
                    'zillow_id': str(data['zpid']),
                    'address': 'Property found',  # We'll get full details later
                    'current_value': None,  # Will be fetched separately
                    'last_updated': datetime.utcnow().isoformat()
                }
            
            return None
            
        except Exception as e:
            logger.error(f"Error parsing RapidAPI Zillow response: {e}")
            return None
    
    async def update_user_properties(self, user_id: str) -> Dict[str, Any]:
        """Update all properties for a user."""
        db = SessionLocal()
        try:
            # Get user's properties
            properties = db.query(Property).filter(Property.user_id == user_id).all()
            
            if not properties:
                return {'updated': 0, 'failed': 0, 'message': 'No properties found'}
            
            updated_count = 0
            failed_count = 0
            
            for property in properties:
                try:
                    # Check if we need to update (avoid rate limits)
                    if property.last_updated and \
                       (datetime.utcnow() - property.last_updated).total_seconds() < self.cache_duration:
                        continue
                    
                    # Get updated data from Zillow
                    if property.zillow_id:
                        data = await self.get_property_details(property.zillow_id)
                    else:
                        # Search by address if no Zillow ID
                        data = await self.search_property(
                            property.address, 
                            property.city, 
                            property.state, 
                            property.zip_code
                        )
                    
                    if data:
                        # Update property with new data
                        property.current_value = data.get('current_value')
                        property.zestimate = data.get('current_value')
                        property.rent_estimate = data.get('rent_estimate')
                        property.last_updated = datetime.utcnow()
                        
                        # Update other fields if available
                        if data.get('zillow_id'):
                            property.zillow_id = data['zillow_id']
                        if data.get('zillow_url'):
                            property.zillow_url = data['zillow_url']
                        
                        db.commit()
                        updated_count += 1
                        logger.info(f"Updated property {property.address}")
                    else:
                        failed_count += 1
                        logger.warning(f"Failed to get data for property {property.address}")
                    
                    # Rate limiting
                    await asyncio.sleep(self.rate_limit_delay)
                    
                except Exception as e:
                    logger.error(f"Error updating property {property.address}: {e}")
                    failed_count += 1
            
            return {
                'updated': updated_count,
                'failed': failed_count,
                'total': len(properties),
                'message': f'Updated {updated_count} properties, {failed_count} failed'
            }
            
        finally:
            db.close()


# Global service instance
zillow_service = ZillowService()
