"""Plaid API client wrapper."""
from typing import Dict, Any, Optional
from datetime import date, datetime, timedelta
import plaid
from plaid.api import plaid_api
from plaid.model.products import Products
from plaid.model.country_code import CountryCode
from plaid.model.link_token_create_request import LinkTokenCreateRequest
from plaid.model.link_token_create_request_update import LinkTokenCreateRequestUpdate
from plaid.model.link_token_create_request_user import LinkTokenCreateRequestUser
from plaid.model.link_token_transactions import LinkTokenTransactions
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from plaid.model.transactions_sync_request import TransactionsSyncRequest
from plaid.model.transactions_get_request import TransactionsGetRequest
from plaid.model.investments_holdings_get_request import InvestmentsHoldingsGetRequest
from plaid.model.investments_transactions_get_request import InvestmentsTransactionsGetRequest
from plaid.model.item_remove_request import ItemRemoveRequest
from plaid.model.accounts_get_request import AccountsGetRequest
from plaid.model.institutions_get_by_id_request import InstitutionsGetByIdRequest
from plaid.model.institutions_get_by_id_request_options import InstitutionsGetByIdRequestOptions
from plaid.model.liabilities_get_request import LiabilitiesGetRequest

from app.config import settings


class PlaidClient:
    """Wrapper around Plaid API client."""
    
    def __init__(self):
        configuration = plaid.Configuration(
            host=self._get_plaid_host(),
            api_key={
                'clientId': settings.plaid_client_id,
                'secret': settings.plaid_secret,
            }
        )
        api_client = plaid.ApiClient(configuration)
        self.client = plaid_api.PlaidApi(api_client)
    
    def _get_plaid_host(self) -> str:
        """Get Plaid API host based on environment."""
        # For plaid-python v37+, use direct URLs
        env_map = {
            'sandbox': 'https://sandbox.plaid.com',
            'development': 'https://development.plaid.com',
            'production': 'https://production.plaid.com',
        }
        return env_map.get(settings.plaid_env, 'https://sandbox.plaid.com')
    
    def create_link_token(
        self,
        user_id: str,
        user_name: Optional[str] = None,
        update_mode_access_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a Link token. In update mode the existing item is preserved and
        liabilities consent is requested alongside re-authentication."""
        user = LinkTokenCreateRequestUser(client_user_id=user_id)
        
        if update_mode_access_token:
            request_params = {
                'user': user,
                'client_name': settings.app_name,
                'country_codes': [CountryCode('US')],
                'language': 'en',
                'access_token': update_mode_access_token,
                'additional_consented_products': [Products('liabilities')],
                # Lets the user add a replacement card without creating a new connection.
                'update': LinkTokenCreateRequestUpdate(account_selection_enabled=True),
            }
        else:
            products = [Products('transactions')]
            additional_consented_products = [Products('liabilities')]
            transactions_config = LinkTokenTransactions(days_requested=730)
            request_params = {
                'user': user,
                'client_name': settings.app_name,
                'products': products,
                'additional_consented_products': additional_consented_products,
                'country_codes': [CountryCode('US')],
                'language': 'en',
                'transactions': transactions_config,
            }
        
        if settings.plaid_webhook_url:
            request_params['webhook'] = settings.plaid_webhook_url
        
        if settings.plaid_redirect_uri:
            request_params['redirect_uri'] = settings.plaid_redirect_uri
        
        request = LinkTokenCreateRequest(**request_params)
        response = self.client.link_token_create(request)
        
        # Convert expiration datetime to ISO string
        expiration = response['expiration']
        if hasattr(expiration, 'isoformat'):
            expiration = expiration.isoformat()
        
        return {
            'link_token': response['link_token'],
            'expiration': expiration
        }
    
    def exchange_public_token(self, public_token: str) -> Dict[str, Any]:
        """Exchange public token for access token."""
        request = ItemPublicTokenExchangeRequest(public_token=public_token)
        response = self.client.item_public_token_exchange(request)
        return {
            'access_token': response['access_token'],
            'item_id': response['item_id']
        }
    
    def get_accounts(self, access_token: str) -> Dict[str, Any]:
        """Get accounts for an Item."""
        request = AccountsGetRequest(access_token=access_token)
        response = self.client.accounts_get(request)
        return {
            'accounts': response['accounts'],
            'item': response['item']
        }

    def get_liabilities(self, access_token: str) -> Dict[str, Any]:
        """Get liabilities (credit card statement balance, due dates, etc.) for an Item.
        Requires the Item to have been linked with the 'liabilities' product.
        Returns dict with 'accounts', 'credit' (list of credit card liability dicts)."""
        request = LiabilitiesGetRequest(access_token=access_token)
        response = self.client.liabilities_get(request)
        liabilities = getattr(response, 'liabilities', None) or (response.get('liabilities') if isinstance(response, dict) else None)
        credit_list = getattr(liabilities, 'credit', None) if liabilities else None
        credit_list = credit_list or []
        credit = []
        for cc in credit_list:
            last_statement_issue_date = getattr(cc, 'last_statement_issue_date', None)
            next_payment_due_date = getattr(cc, 'next_payment_due_date', None)
            last_payment_date = getattr(cc, 'last_payment_date', None)
            credit.append({
                'account_id': getattr(cc, 'account_id', None),
                'last_statement_balance': getattr(cc, 'last_statement_balance', None),
                'last_statement_issue_date': last_statement_issue_date.isoformat() if hasattr(last_statement_issue_date, 'isoformat') else last_statement_issue_date,
                'minimum_payment_amount': getattr(cc, 'minimum_payment_amount', None),
                'next_payment_due_date': next_payment_due_date.isoformat() if hasattr(next_payment_due_date, 'isoformat') else next_payment_due_date,
                'last_payment_amount': getattr(cc, 'last_payment_amount', None),
                'last_payment_date': last_payment_date.isoformat() if hasattr(last_payment_date, 'isoformat') else last_payment_date,
                'is_overdue': getattr(cc, 'is_overdue', None),
            })
        return {'accounts': getattr(response, 'accounts', None) or (response.get('accounts') if isinstance(response, dict) else []), 'credit': credit}
    
    def sync_transactions(
        self,
        access_token: str,
        cursor: Optional[str] = None
    ) -> Dict[str, Any]:
        """Sync transactions using /transactions/sync."""
        # Build request params - only include cursor if it's not None
        request_params = {'access_token': access_token}
        if cursor is not None:
            request_params['cursor'] = cursor
        
        request = TransactionsSyncRequest(**request_params)
        response = self.client.transactions_sync(request)
        return {
            'added': response.get('added', []),
            'modified': response.get('modified', []),
            'removed': response.get('removed', []),
            'next_cursor': response['next_cursor'],
            'has_more': response['has_more']
        }
    
    def get_transactions(
        self,
        access_token: str,
        start_date: date,
        end_date: date,
        options: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Get transactions using /transactions/get with date range (for full historical sync)."""
        request_params = {
            'access_token': access_token,
            'start_date': start_date,
            'end_date': end_date
        }
        if options:
            request_params['options'] = options
        
        request = TransactionsGetRequest(**request_params)
        response = self.client.transactions_get(request)
        return {
            'transactions': response.get('transactions', []),
            'total_transactions': response.get('total_transactions', 0),
            'accounts': response.get('accounts', [])
        }
    
    def get_holdings(self, access_token: str) -> Dict[str, Any]:
        """Get investment holdings."""
        request = InvestmentsHoldingsGetRequest(access_token=access_token)
        response = self.client.investments_holdings_get(request)
        return {
            'accounts': response['accounts'],
            'holdings': response.get('holdings', []),
            'securities': response.get('securities', [])
        }
    
    def get_investment_transactions(
        self,
        access_token: str,
        start_date: date,
        end_date: date
    ) -> Dict[str, Any]:
        """Get investment transactions."""
        request = InvestmentsTransactionsGetRequest(
            access_token=access_token,
            start_date=start_date,
            end_date=end_date
        )
        response = self.client.investments_transactions_get(request)
        return {
            'investment_transactions': response.get('investment_transactions', []),
            'securities': response.get('securities', []),
            'accounts': response['accounts']
        }
    
    def remove_item(self, access_token: str) -> Dict[str, Any]:
        """Remove an Item."""
        request = ItemRemoveRequest(access_token=access_token)
        response = self.client.item_remove(request)
        return {'removed': response.get('removed', False)}
    
    def get_institution_by_id(self, institution_id: str) -> Optional[Dict[str, Any]]:
        """Get institution details by ID."""
        try:
            # Include display data to get logo
            options = InstitutionsGetByIdRequestOptions(include_optional_metadata=True)
            request = InstitutionsGetByIdRequest(
                institution_id=institution_id,
                country_codes=[CountryCode('US')],
                options=options
            )
            response = self.client.institutions_get_by_id(request)
            
            # Plaid Python SDK returns response objects, not dicts
            # Access the institution attribute directly
            institution = response.institution if hasattr(response, 'institution') else None
            
            if not institution:
                print(f"No institution found in response for {institution_id}")
                return None
            
            # Extract data from the institution object
            institution_id_val = institution.institution_id if hasattr(institution, 'institution_id') else None
            name = institution.name if hasattr(institution, 'name') else None
            logo = institution.logo if hasattr(institution, 'logo') else None
            primary_color = institution.primary_color if hasattr(institution, 'primary_color') else None
            url = institution.url if hasattr(institution, 'url') else None
            
            # Logo might be a base64 string or None
            if logo:
                # Ensure logo is a string (it might already be base64)
                logo_str = logo if isinstance(logo, str) else str(logo)
            else:
                logo_str = None
            
            return {
                'institution_id': institution_id_val,
                'name': name,
                'logo': logo_str,  # Base64 encoded logo string
                'primary_color': primary_color,
                'url': url
            }
        except Exception as e:
            # If institution lookup fails, return None
            print(f"Failed to get institution {institution_id}: {e}")
            import traceback
            traceback.print_exc()
            return None


# Singleton instance
plaid_client = PlaidClient()

