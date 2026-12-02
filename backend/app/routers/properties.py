"""Property management API endpoints."""
from datetime import datetime
import logging
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.database import get_db
from app.errors import log_error_reference
from app.models import Account, Item, Property, User
from app.rate_limit import rate_limit
from app.routers.auth import get_current_user
from app.services.zillow_service import zillow_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/properties", tags=["properties"])


class PropertyCreate(BaseModel):
    """Property creation schema."""
    address: str
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    mortgage_balance: Optional[float] = None
    mortgage_account_id: Optional[UUID] = None


class PropertyResponse(BaseModel):
    """Property response schema."""
    id: UUID
    address: str
    city: Optional[str]
    state: Optional[str]
    zip_code: Optional[str]
    current_value: Optional[float]
    zestimate: Optional[float]
    rent_estimate: Optional[float]
    property_type: Optional[str]
    bedrooms: Optional[int]
    bathrooms: Optional[float]
    square_feet: Optional[int]
    lot_size: Optional[float]
    year_built: Optional[int]
    last_sold_date: Optional[datetime]
    last_sold_price: Optional[float]
    mortgage_balance: Optional[float]
    mortgage_account_id: Optional[UUID]
    price_history: Optional[list]
    zillow_id: Optional[str]
    zillow_url: Optional[str]
    last_updated: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class PropertyUpdate(BaseModel):
    """Property update schema."""
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    mortgage_balance: Optional[float] = None
    mortgage_account_id: Optional[UUID] = None


def _require_owned_account(db: Session, account_id: UUID, user_id: UUID) -> None:
    """Raise 404 unless the account belongs to one of the user's items."""
    owned = db.query(Account.id).join(Item).filter(
        Account.id == account_id,
        Item.user_id == user_id
    ).first()
    if not owned:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mortgage account not found"
        )


# Adding or refreshing a property calls the paid Zillow API.
_zillow_rate_limit = Depends(rate_limit("zillow", 20, 60, per="user"))
_zillow_refresh_all_rate_limit = Depends(rate_limit("zillow-all", 5, 60, per="user"))


@router.get("/", response_model=List[PropertyResponse])
async def get_properties(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all properties for the current user."""
    properties = db.query(Property).filter(Property.user_id == current_user.id).all()
    return properties


@router.post("/", response_model=PropertyResponse, dependencies=[_zillow_rate_limit])
async def create_property(
    property_data: PropertyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new property and fetch data from Zillow."""
    # Check if property already exists
    existing = db.query(Property).filter(
        Property.user_id == current_user.id,
        Property.address == property_data.address
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Property with this address already exists"
        )
    
    if property_data.mortgage_account_id is not None:
        _require_owned_account(db, property_data.mortgage_account_id, current_user.id)
    
    # Create new property
    property = Property(
        user_id=current_user.id,
        address=property_data.address,
        city=property_data.city,
        state=property_data.state,
        zip_code=property_data.zip_code,
        mortgage_balance=property_data.mortgage_balance,
        mortgage_account_id=property_data.mortgage_account_id,
        created_at=datetime.utcnow()
    )
    
    db.add(property)
    db.commit()
    db.refresh(property)
    
    # Fetch data from Zillow
    try:
        zillow_data = await zillow_service.search_property(
            property_data.address,
            property_data.city,
            property_data.state,
            property_data.zip_code
        )
        
        if zillow_data:
            # Update property with Zillow data
            property.current_value = zillow_data.get('current_value')
            property.zestimate = zillow_data.get('current_value')
            property.rent_estimate = zillow_data.get('rent_estimate')
            property.property_type = zillow_data.get('property_type')
            property.bedrooms = zillow_data.get('bedrooms')
            property.bathrooms = zillow_data.get('bathrooms')
            property.square_feet = zillow_data.get('square_feet')
            property.lot_size = zillow_data.get('lot_size')
            property.year_built = zillow_data.get('year_built')
            property.last_sold_date = zillow_data.get('last_sold_date')
            property.last_sold_price = zillow_data.get('last_sold_price')
            property.zillow_id = zillow_data.get('zillow_id')
            property.zillow_url = zillow_data.get('zillow_url')
            property.last_updated = datetime.utcnow()
            
            db.commit()
            db.refresh(property)
            
    except Exception as e:
        # Property created but Zillow data fetch or save failed. Roll back so
        # the session is usable and the saved property can still be returned.
        log_error_reference(logger, "Zillow lookup for a new property failed", e)
        db.rollback()
        db.refresh(property)
    
    return property


@router.get("/{property_id}", response_model=PropertyResponse)
async def get_property(
    property_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get a specific property."""
    property = db.query(Property).filter(
        Property.id == property_id,
        Property.user_id == current_user.id
    ).first()
    
    if not property:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property not found"
        )
    
    return property


@router.put("/{property_id}", response_model=PropertyResponse)
async def update_property(
    property_id: UUID,
    property_data: PropertyUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update a property."""
    property = db.query(Property).filter(
        Property.id == property_id,
        Property.user_id == current_user.id
    ).first()
    
    if not property:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property not found"
        )
    
    # Update fields
    if property_data.address is not None:
        property.address = property_data.address
    if property_data.city is not None:
        property.city = property_data.city
    if property_data.state is not None:
        property.state = property_data.state
    if property_data.zip_code is not None:
        property.zip_code = property_data.zip_code
    if property_data.mortgage_balance is not None:
        property.mortgage_balance = property_data.mortgage_balance
    if property_data.mortgage_account_id is not None:
        _require_owned_account(db, property_data.mortgage_account_id, current_user.id)
        property.mortgage_account_id = property_data.mortgage_account_id
    
    db.commit()
    db.refresh(property)
    
    return property


@router.delete("/{property_id}")
async def delete_property(
    property_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a property."""
    property = db.query(Property).filter(
        Property.id == property_id,
        Property.user_id == current_user.id
    ).first()
    
    if not property:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property not found"
        )
    
    db.delete(property)
    db.commit()
    
    return {"message": "Property deleted successfully"}


@router.post("/{property_id}/refresh", dependencies=[_zillow_rate_limit])
async def refresh_property(
    property_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Refresh property data from Zillow."""
    property = db.query(Property).filter(
        Property.id == property_id,
        Property.user_id == current_user.id
    ).first()
    
    if not property:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property not found"
        )
    
    try:
        # Fetch updated data from Zillow
        if property.zillow_id:
            zillow_data = await zillow_service.get_property_details(property.zillow_id)
        else:
            zillow_data = await zillow_service.search_property(
                property.address,
                property.city,
                property.state,
                property.zip_code
            )
        
        if zillow_data:
            # Update property with new data
            property.current_value = zillow_data.get('current_value')
            property.zestimate = zillow_data.get('current_value')
            property.rent_estimate = zillow_data.get('rent_estimate')
            property.last_updated = datetime.utcnow()
            
            # Update other fields if available
            if zillow_data.get('zillow_id'):
                property.zillow_id = zillow_data['zillow_id']
            if zillow_data.get('zillow_url'):
                property.zillow_url = zillow_data['zillow_url']
            
            db.commit()
            db.refresh(property)
            
            return {"message": "Property refreshed successfully", "property": property}
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to fetch data from Zillow"
            )
            
    except HTTPException:
        raise
    except Exception as e:
        reference = log_error_reference(logger, "Refreshing a property failed", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error refreshing property. Reference: {reference}"
        ) from e


@router.post("/refresh-all", dependencies=[_zillow_refresh_all_rate_limit])
async def refresh_all_properties(
    current_user: User = Depends(get_current_user)
):
    """Refresh all properties for the current user."""
    try:
        result = await zillow_service.update_user_properties(str(current_user.id))
        return result
    except Exception as e:
        reference = log_error_reference(logger, "Refreshing all properties failed", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error refreshing properties. Reference: {reference}"
        ) from e
