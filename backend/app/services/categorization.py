"""Transaction categorization service - Hybrid rule-based + AI approach."""
import re
from typing import Optional, List
from decimal import Decimal

from app.config import settings


# Standard category taxonomy - consistent single-word or short categories
CATEGORIES = [
    "Food & Dining",
    "Groceries",
    "Transportation",
    "Shopping",
    "Entertainment",
    "Bills & Utilities",
    "Healthcare",
    "Travel",
    "Gas & Fuel",
    "Home & Garden",
    "Fitness & Sports",
    "Education",
    "Personal Care",
    "Gifts & Donations",
    "Fees & Charges",
    "Loan Payments",
    "Credit Card Payment",
    "Transfer",
    "Income",
    "Refund",
    "Software",
    "Other"
]


# Rule-based categorization for common merchants
MERCHANT_RULES = {
    # Food & Dining
    r'starbucks|dunkin|coffee|cafe|cafeteria': 'Food & Dining',
    r'mcdonalds|mcdonald|burger king|wendy|kfc|taco bell|chipotle|subway|panera': 'Food & Dining',
    r'pizza|domino|papa john': 'Food & Dining',
    r'restaurant|diner|grill|bistro|eatery': 'Food & Dining',
    
    # Groceries
    r'whole foods|trader joe|safeway|kroger|albertsons|publix|wegmans': 'Groceries',
    r'walmart|target|costco|sam\'?s club': 'Groceries',
    r'grocery|supermarket|market': 'Groceries',
    
    # Transportation
    r'uber|lyft|taxi|cab': 'Transportation',
    r'parking|park meter': 'Transportation',
    r'toll|bridge|highway': 'Transportation',
    r'transit|metro|subway|bus|bart|mta': 'Transportation',
    
    # Gas & Fuel
    r'shell|chevron|exxon|mobil(?!e)|bp |texaco|arco|76|conoco|sunoco': 'Gas & Fuel',
    r'gas station|fuel|petrol': 'Gas & Fuel',
    
    # Shopping
    r'amazon|amzn': 'Shopping',
    r'ebay|etsy': 'Shopping',
    r'best buy|apple store|microsoft store': 'Shopping',
    r'home depot|lowe\'?s|ace hardware': 'Home & Garden',
    
    # Software
    r'openai|cursor|anthropic|claude|plaid|linkedin|deleteme': 'Software',

    # Entertainment
    r'netflix|hulu|disney\+|spotify|apple music|youtube premium': 'Entertainment',
    r'theater|cinema|movie|amc': 'Entertainment',
    r'steam|playstation|xbox|nintendo': 'Entertainment',
    
    # Travel
    r'airline|airways|united|delta|american airlines|southwest|jetblue': 'Travel',
    r'hotel|marriott|hilton|hyatt|airbnb|booking\.com': 'Travel',
    r'expedia|travelocity|kayak': 'Travel',
    
    # Bills & Utilities
    r'electric|power|utility|pg&e|pge|water|gas company': 'Bills & Utilities',
    r'verizon|at&t|t-mobile|sprint|comcast|spectrum|xfinity': 'Bills & Utilities',
    r'insurance|geico|state farm|allstate|progressive': 'Bills & Utilities',
    
    # Healthcare
    r'pharmacy|cvs|walgreens|rite aid': 'Healthcare',
    r'hospital|clinic|medical|doctor|dentist|dental': 'Healthcare',
    
    # Fitness
    r'gym|fitness|planet fitness|24 hour|equinox|peloton': 'Fitness & Sports',
    r'yoga|pilates': 'Fitness & Sports',
    
    # Transfer/Payment (check BEFORE fees to prioritize these)
    # Note: Credit card & loan payments now detected dynamically
    r'epay|e-pay|electronic payment|ach payment': 'Transfer',
    r'overdraft protection|overdraft transfer': 'Transfer',
    r'atm withdrawal|atm withdrwl|cash withdrawal': 'Transfer',
    r'payment|transfer|zelle|venmo|paypal|cash app': 'Transfer',
    r'wire transfer|direct deposit': 'Transfer',
    
    # Fees (check AFTER transfers)
    r'fee$|^fee |service charge': 'Fees & Charges',
    r'interest charge|late fee|overdraft fee|nsf fee': 'Fees & Charges',
    r'monthly fee|annual fee|maintenance fee': 'Fees & Charges',
}


class CategorizationService:
    """Hybrid categorization service using rules + AI."""
    
    def __init__(self):
        self.openai_client = None
        self._loan_patterns_cache = None
        self._loan_patterns_cache_time = None
        
        if settings.enable_ai_categorization and settings.openai_api_key:
            # Skip if using placeholder key
            if settings.openai_api_key == "your_openai_api_key_here":
                print("Note: Using placeholder OpenAI API key. AI categorization disabled.")
                return
            
            try:
                from openai import OpenAI
                # Initialize without proxies argument to avoid compatibility issues
                self.openai_client = OpenAI(
                    api_key=settings.openai_api_key,
                    max_retries=2,
                    timeout=30.0
                )
            except ImportError:
                print("Warning: openai package not installed. AI categorization disabled.")
            except Exception as e:
                print(f"Warning: Failed to initialize OpenAI client: {e}")
    
    def _get_loan_patterns(self, db=None) -> List[str]:
        """
        Dynamically generate loan payment detection patterns based on actual loan accounts.
        Returns list of regex patterns to match against merchant names.
        """
        import time
        
        # Cache patterns for 5 minutes to avoid DB queries on every transaction
        if self._loan_patterns_cache and self._loan_patterns_cache_time:
            if time.time() - self._loan_patterns_cache_time < 300:  # 5 minutes
                return self._loan_patterns_cache
        
        patterns = []
        
        if db:
            try:
                from app.models import Account
                
                # Get all active loan accounts
                loan_accounts = db.query(Account).filter(
                    Account.type == 'loan',
                    Account.is_active == True
                ).all()
                
                for loan in loan_accounts:
                    # Pattern 1: Match account mask (last 4 digits)
                    if loan.mask:
                        patterns.append(f'{loan.mask}')
                    
                    # Pattern 2: Match institution patterns
                    # Common patterns: "BANK NAME ... LOAN/MTG ... ID:XXXXXmask"
                    # We'll look for combinations of keywords + mask
                
                # Update cache
                self._loan_patterns_cache = patterns
                self._loan_patterns_cache_time = time.time()
                
            except Exception as e:
                print(f"Warning: Failed to load loan patterns: {e}")
        
        return patterns
    
    def _get_credit_card_patterns(self, db=None) -> List[str]:
        """
        Dynamically generate credit card patterns based on actual credit card accounts.
        Returns list of account masks to match against transaction descriptions.
        """
        import time
        
        # Use same caching mechanism
        if hasattr(self, '_credit_patterns_cache') and self._credit_patterns_cache and hasattr(self, '_credit_patterns_cache_time'):
            if time.time() - self._credit_patterns_cache_time < 300:  # 5 minutes
                return self._credit_patterns_cache
        
        patterns = []
        
        if db:
            try:
                from app.models import Account
                
                # Get all active credit card accounts
                credit_accounts = db.query(Account).filter(
                    Account.type == 'credit',
                    Account.is_active == True
                ).all()
                
                for card in credit_accounts:
                    if card.mask:
                        patterns.append(card.mask)
                
                # Update cache
                self._credit_patterns_cache = patterns
                self._credit_patterns_cache_time = time.time()
                
            except Exception as e:
                print(f"Warning: Failed to load credit card patterns: {e}")
        
        return patterns
    
    def is_loan_payment(self, merchant: Optional[str], db=None) -> bool:
        """
        Check if transaction is a loan payment by matching against dynamic patterns.
        Uses loan account masks and common loan payment keywords.
        """
        if not merchant:
            return False
        
        merchant_lower = merchant.lower()
        
        # Generic loan/mortgage keywords (not hardcoded account-specific)
        loan_keywords = [
            'loan',
            'mortgage',
            'mtg',
            'auto loan',
            'car loan',
            'student loan',
            'home loan',
            'pmts',  # payments
            'pymt',  # payment
        ]
        
        # Check if merchant contains loan keywords
        has_loan_keyword = any(keyword in merchant_lower for keyword in loan_keywords)
        
        if not has_loan_keyword:
            return False
        
        # Get dynamic patterns from loan accounts
        loan_patterns = self._get_loan_patterns(db)
        
        # If we have specific loan account masks, check if merchant contains them
        if loan_patterns:
            for pattern in loan_patterns:
                if pattern and pattern in merchant:
                    return True
        
        # If no specific patterns but has loan keywords + payment indicators
        # Look for patterns like "BANK ... LOAN ... ID:" or "BANK ... MTG ... DES:"
        if has_loan_keyword and ('des:' in merchant_lower or 'id:' in merchant_lower):
            return True
        
        return False
    
    def is_credit_card_payment(self, merchant: Optional[str], db=None) -> bool:
        """
        Check if transaction is a credit card payment by matching against dynamic patterns.
        Uses credit card account masks and common payment keywords.
        """
        if not merchant:
            return False
        
        merchant_lower = merchant.lower()
        
        # Credit card payment keywords
        cc_keywords = [
            'credit card',
            'credit crd',
            'crd pymt',
            'card payment',
            'cc payment',
        ]
        
        # Check if merchant contains credit card keywords
        has_cc_keyword = any(keyword in merchant_lower for keyword in cc_keywords)
        
        if not has_cc_keyword:
            return False
        
        # Get dynamic patterns from credit card accounts
        cc_patterns = self._get_credit_card_patterns(db)
        
        # If we have specific credit card masks, check if merchant contains them
        if cc_patterns:
            for pattern in cc_patterns:
                if pattern and pattern in merchant:
                    return True
        
        # If no specific patterns but has credit card keywords + payment/transfer indicators
        # Look for patterns like "BANK CREDIT CRD ... ID:" or "... EPAY ... CREDIT"
        payment_indicators = ['epay', 'e-pay', 'payment', 'pymt', 'des:', 'id:']
        has_payment_indicator = any(ind in merchant_lower for ind in payment_indicators)
        
        if has_cc_keyword and has_payment_indicator:
            return True
        
        return False
    
    def is_incoming_zelle(
        self,
        merchant: Optional[str],
        amount: Optional[Decimal] = None,
        description: Optional[str] = None,
    ) -> bool:
        """Zelle money in. Amount wins when we have it; otherwise the bank says payment from."""
        text = f"{merchant or ''} {description or ''}"
        if not re.search(r'\bzelle\b', text, re.IGNORECASE):
            return False
        if amount is not None:
            return amount > 0
        return re.search(r'\bpayment from\b', text, re.IGNORECASE) is not None

    def categorize_by_rules(self, merchant: Optional[str], db=None) -> Optional[str]:
        """
        Rule-based categorization for common merchants.
        Returns category if match found, None otherwise.
        
        Args:
            merchant: Merchant name to categorize
            db: Optional database session for dynamic loan pattern matching
        """
        if not merchant:
            return None
        
        merchant_lower = merchant.lower().strip()

        # Money received through Zelle is income. Check before the gas and
        # transfer rules, which match digits and the word "zelle" in the same line.
        if self.is_incoming_zelle(merchant):
            return "Income"
        
        # FIRST: Check for credit card payments (dynamic, not hardcoded)
        if self.is_credit_card_payment(merchant, db):
            return "Credit Card Payment"
        
        # SECOND: Check for loan payments (dynamic, not hardcoded)
        if self.is_loan_payment(merchant, db):
            return "Loan Payments"
        
        # THIRD: Try static merchant rules. The generic payment rule also matches
        # the word "mobile", which is not a category decision. Leave those for OpenAI.
        leave_for_ai = re.compile(
            r'payment thank you|mobile banking payment to crd|\bmobile\b.*\bdeposit\b|deposit \*mobile|mobile.{0,40}bill|bill.{0,40}mobile',
            re.IGNORECASE,
        )
        for pattern, category in MERCHANT_RULES.items():
            if pattern == r'payment|transfer|zelle|venmo|paypal|cash app' and leave_for_ai.search(merchant_lower):
                continue
            if re.search(pattern, merchant_lower, re.IGNORECASE):
                return category
        
        return None
    
    def categorize_by_ai(
        self,
        merchant: Optional[str],
        amount: Optional[Decimal] = None,
        existing_description: Optional[str] = None
    ) -> str:
        """
        AI-based categorization using OpenAI.
        ONLY used for transaction categorization.
        Returns a category from the predefined taxonomy.
        """
        if not self.openai_client:
            return "Other"
        
        if not merchant and not existing_description:
            return "Other"
        
        # Build context for the AI
        context_parts = []
        if merchant:
            context_parts.append(f"Merchant: {merchant}")
        if existing_description:
            context_parts.append(f"Description: {existing_description}")
        if amount:
            amount_str = f"${abs(amount):.2f}"
            direction = "expense" if amount < 0 else "income"
            context_parts.append(f"Amount: {amount_str} ({direction})")
        
        transaction_context = "\n".join(context_parts)
        
        # Prepare the prompt - strict categorization only
        prompt = f"""You are a financial transaction categorizer. Your ONLY job is to categorize transactions.

Transaction details:
{transaction_context}

Available categories:
{', '.join(CATEGORIES)}

Task: Return ONLY the most appropriate category name from the list above. 
Response format: Return only the category name, nothing else.

Category:"""
        
        try:
            response = self.openai_client.chat.completions.create(
                model=settings.openai_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a transaction categorizer. You only categorize financial transactions. Return only the category name, nothing else."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                temperature=0.1,  # Low temperature for consistent results
                max_completion_tokens=20,  # Short response - just the category
                extra_body={"reasoning_effort": "none"},
            )
            
            category = (response.choices[0].message.content or "").strip()
            if not category:
                return None
            
            # Validate the response is in our taxonomy
            if category in CATEGORIES:
                return category
            
            # Try fuzzy match if exact match fails
            category_lower = category.lower()
            for valid_cat in CATEGORIES:
                if category_lower in valid_cat.lower() or valid_cat.lower() in category_lower:
                    return valid_cat

            return "Other"

        except Exception as e:
            print(f"AI categorization failed: {e}")
            return None

    @staticmethod
    def _merchant_key(merchant: Optional[str]) -> Optional[str]:
        if not merchant or not merchant.strip():
            return None
        return merchant.strip().lower()

    def cached_category(self, merchant: Optional[str], db=None) -> Optional[str]:
        """Category already learned for this store. None when the store is new."""
        key = self._merchant_key(merchant)
        if not key:
            return None
        if not hasattr(self, "_merchant_categories"):
            self._merchant_categories = {}
        if key in self._merchant_categories:
            return self._merchant_categories[key]
        if db is None:
            return None
        from app.models import MerchantCategory
        row = db.query(MerchantCategory).filter(MerchantCategory.merchant_key == key).first()
        if row is None:
            return None
        self._merchant_categories[key] = row.category
        return row.category

    def remember_category(self, merchant: Optional[str], category: Optional[str], db=None) -> None:
        """Save a store's category after OpenAI returns one."""
        key = self._merchant_key(merchant)
        if not key or not category or category not in CATEGORIES or db is None:
            return
        if not hasattr(self, "_merchant_categories"):
            self._merchant_categories = {}
        self._merchant_categories[key] = category
        from app.models import MerchantCategory
        row = db.query(MerchantCategory).filter(MerchantCategory.merchant_key == key).first()
        if row is None:
            db.add(MerchantCategory(merchant_key=key, category=category))
        else:
            row.category = category
    
    def categorize_transaction(
        self,
        merchant: Optional[str],
        amount: Optional[Decimal] = None,
        existing_category: Optional[str] = None,
        existing_description: Optional[str] = None,
        db = None
    ) -> str:
        """
        Hybrid categorization: Try rules first, fall back to AI.
        
        Args:
            merchant: Merchant name
            amount: Transaction amount (negative for expenses)
            existing_category: Category from Plaid (if any)
            existing_description: Transaction description
        
        Returns:
            Category string from the predefined taxonomy
        """
        if self.is_incoming_zelle(merchant, amount, existing_description):
            return "Income"

        # If we already have a valid category from Plaid, use it
        if existing_category and existing_category.strip():
            # Map Plaid categories to our taxonomy if needed
            plaid_cat = existing_category.strip()
            
            # Simple mapping of common Plaid categories to our taxonomy
            plaid_mapping = {
                'food and drink': 'Food & Dining',
                'restaurants': 'Food & Dining',
                'fast food': 'Food & Dining',
                'coffee shop': 'Food & Dining',
                'groceries': 'Groceries',
                'transportation': 'Transportation',
                'taxi': 'Transportation',
                'ride share': 'Transportation',
                'public transportation': 'Transportation',
                'gas': 'Gas & Fuel',
                'gas stations': 'Gas & Fuel',
                'shopping': 'Shopping',
                'general merchandise': 'Shopping',
                'entertainment': 'Entertainment',
                'recreation': 'Entertainment',
                'travel': 'Travel',
                'airlines and aviation services': 'Travel',
                'lodging': 'Travel',
                'healthcare': 'Healthcare',
                'pharmacies': 'Healthcare',
                'gyms and fitness centers': 'Fitness & Sports',
                'bills and utilities': 'Bills & Utilities',
                'internet and cable': 'Bills & Utilities',
                'phone': 'Bills & Utilities',
                'transfer': 'Transfer',
                'payment': 'Transfer',
                'income': 'Income',
                'payroll': 'Income',
            }
            
            plaid_cat_lower = plaid_cat.lower()
            for key, value in plaid_mapping.items():
                if key in plaid_cat_lower:
                    return value
        
        # Try rule-based categorization first (fast, free)
        # Pass db session for dynamic loan pattern matching
        rule_category = self.categorize_by_rules(merchant, db)
        if rule_category:
            return rule_category

        remembered = self.cached_category(merchant, db)
        if remembered:
            return remembered

        # If no rule match and AI is enabled, use AI
        if settings.enable_ai_categorization and self.openai_client:
            category = self.categorize_by_ai(merchant, amount, existing_description)
            if category:
                self.remember_category(merchant, category, db)
                return category

        # Fallback
        return "Other"


# Singleton instance
categorization_service = CategorizationService()

