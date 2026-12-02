"""Duplicate prevention logic for Items and Accounts."""
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from uuid import UUID

from app.models import Item, Account


class DuplicateGuard:
    """Prevent duplicate Items and Accounts."""
    
    @staticmethod
    def check_account_duplicate(
        db: Session,
        user_id: UUID,
        institution_id: str,
        account_mask: Optional[str],
        account_name: Optional[str],
        persistent_account_id: Optional[str] = None
    ) -> Optional[Account]:
        """Check if Account already exists."""
        # First check by persistent_account_id if available
        if persistent_account_id:
            account = db.query(Account).join(Item).filter(
                Item.user_id == user_id,
                Account.institution_id == institution_id,
                Account.persistent_account_id == persistent_account_id,
                Account.is_active == True
            ).first()
            if account:
                return account
        
        # Fallback to mask + name check
        if account_mask and account_name:
            account = db.query(Account).join(Item).filter(
                Item.user_id == user_id,
                Account.institution_id == institution_id,
                Account.mask == account_mask,
                Account.name == account_name,
                Account.is_active == True
            ).first()
            if account:
                return account
        
        return None
    
    @staticmethod
    def validate_link_metadata(
        db: Session,
        user_id: UUID,
        metadata: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Validate link metadata against existing Items/Accounts.
        Returns error dict if duplicate found, None if safe.
        """
        institution_id = metadata.get('institution', {}).get('institution_id')
        if not institution_id:
            return {'error': 'invalid_metadata', 'detail': 'Missing institution_id'}
        
        # Note: We allow multiple Items from the same institution to support
        # users with multiple accounts at the same bank (e.g., personal + business)
        # We only check for duplicate Accounts to prevent adding the same account twice
        
        # Check for duplicate Accounts
        accounts = metadata.get('accounts', [])
        for acc in accounts:
            mask = acc.get('mask')
            name = acc.get('name')
            persistent_id = acc.get('persistent_account_id')
            
            existing_account = DuplicateGuard.check_account_duplicate(
                db, user_id, institution_id, mask, name, persistent_id
            )
            if existing_account:
                return {
                    'error': 'duplicate_account',
                    'detail': f'Account {name} ({mask}) already exists',
                    'account_id': str(existing_account.id)
                }
        
        # No duplicates found
        return None


duplicate_guard = DuplicateGuard()

