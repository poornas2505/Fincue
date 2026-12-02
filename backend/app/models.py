"""SQLAlchemy ORM models."""
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import (
    Column, Boolean, DateTime, Date, Numeric, 
    ForeignKey, Text, LargeBinary, BigInteger, Integer, UniqueConstraint, Index, JSON, func
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
import uuid

from app.database import Base


class User(Base):
    """User model."""
    __tablename__ = "users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(Text, unique=True, nullable=False, index=True)
    name = Column(Text)
    first_name = Column(Text, nullable=True)
    picture = Column(Text)  # Profile picture URL
    google_id = Column(Text, unique=True, nullable=True, index=True)  # Google OAuth ID
    password_hash = Column(Text, nullable=True)  # scrypt hash; null for Google-only accounts
    google_refresh_token_enc = Column(LargeBinary, nullable=True)  # Encrypted; for Drive API
    tier = Column(Text, default='Basic', nullable=False)  # Basic, Plus, or Pro
    city = Column(Text, nullable=True)
    zipcode = Column(Text, nullable=True)
    state = Column(Text, nullable=True)
    country = Column(Text, nullable=True, default='US')  # Default to US, only US allowed for now
    is_active = Column(Boolean, default=True, nullable=False)
    # Carried in every access token. Bumped on sign-out, which invalidates all
    # tokens issued before it.
    token_version = Column(Integer, default=0, server_default="0", nullable=False)
    # When the owner of this address proved it is theirs: by the emailed sign-up
    # link, or by signing in with Google. Null only for password accounts made
    # before sign-up required the link.
    email_verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    @property
    def has_password(self) -> bool:
        """False for accounts that only sign in with Google."""
        return bool(self.password_hash)

    items = relationship("Item", back_populates="user", cascade="all, delete-orphan")
    properties = relationship("Property", back_populates="user", cascade="all, delete-orphan")
    owned_collaborations = relationship("Collaborator", foreign_keys="Collaborator.owner_id", back_populates="owner")
    collaborator_relationships = relationship("Collaborator", foreign_keys="Collaborator.collaborator_id", back_populates="collaborator")


def email_is(column, email: str):
    """Filter: the stored address equals ``email`` (already lowercased), whatever
    its capitals. Rows from before addresses were lowercased may have capitals."""
    return func.lower(column) == email


# One account per address, whatever its capitals.
Index("uq_users_email_lower", func.lower(User.email), unique=True)


class RefreshToken(Base):
    """One refresh token of a sign-in session. Only the SHA-256 hash is stored.

    Each use replaces the token with a new one in the same family. A token
    presented after it was replaced means it leaked, so the family is revoked.
    """
    __tablename__ = "refresh_tokens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    token_hash = Column(Text, unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class SignInCode(Base):
    """Single-use code handed to the browser after Google sign-in.

    The browser swaps it for tokens with a POST, so no token is ever in a URL.
    """
    __tablename__ = "sign_in_codes"

    code_hash = Column(Text, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PendingRegistration(Base):
    """A password sign-up waiting for its emailed link to be confirmed.

    No user row exists until then, so signing up with someone else's address
    creates nothing they could later be linked to. Each sign-up has its own
    row, password and link; only the SHA-256 hash of the link token is stored.
    """
    __tablename__ = "pending_registrations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(Text, nullable=False, index=True)
    name = Column(Text)
    password_hash = Column(Text, nullable=False)
    token_hash = Column(Text, unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Item(Base):
    """Plaid Item model."""
    __tablename__ = "items"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    institution_id = Column(Text, nullable=False)
    plaid_item_id = Column(Text, nullable=True)  # Plaid's item_id for webhook mapping
    access_token_enc = Column(LargeBinary, nullable=False)
    cursor = Column(Text)  # for transactions/sync
    status = Column(Text, nullable=False, default="active")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_sync_at = Column(DateTime)
    
    user = relationship("User", back_populates="items")
    accounts = relationship("Account", back_populates="item", cascade="all, delete-orphan")
    
    __table_args__ = (
        UniqueConstraint("user_id", "institution_id", name="uq_user_institution"),
    )


class Account(Base):
    """Account model."""
    __tablename__ = "accounts"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    item_id = Column(UUID(as_uuid=True), ForeignKey("items.id"), nullable=False)
    institution_id = Column(Text, nullable=False)
    provider_account_id = Column(Text, nullable=False)
    name = Column(Text)
    account_holder_name = Column(Text, nullable=True)
    mask = Column(Text)
    type = Column(Text)
    subtype = Column(Text)
    persistent_account_id = Column(Text)
    is_active = Column(Boolean, default=True, nullable=False)
    currency = Column(Text, default="USD")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    item = relationship("Item", back_populates="accounts")
    balances = relationship("Balance", back_populates="account", cascade="all, delete-orphan")
    transactions = relationship("Transaction", back_populates="account", cascade="all, delete-orphan")
    holdings = relationship("Holding", back_populates="account", cascade="all, delete-orphan")
    investment_transactions = relationship("InvestmentTransaction", back_populates="account", cascade="all, delete-orphan")
    recurring_items = relationship("RecurringItem", back_populates="account", cascade="all, delete-orphan")
    properties = relationship("Property", back_populates="mortgage_account")
    liability = relationship("AccountLiability", back_populates="account", uselist=False, cascade="all, delete-orphan")
    
    __table_args__ = (
        UniqueConstraint("item_id", "provider_account_id", name="uq_item_provider_account"),
        UniqueConstraint("institution_id", "persistent_account_id", name="uq_institution_persistent_account"),
        UniqueConstraint("item_id", "mask", "name", name="uq_item_mask_name"),
        Index("ix_accounts_institution_id", "institution_id"),
    )


class FinanceReview(Base):
    """Latest hourly reading of the finance catalog by the local model."""
    __tablename__ = "finance_reviews"

    id = Column(BigInteger, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    model = Column(Text, nullable=False)
    assessment = Column(Text, nullable=False)
    catalog_chars = Column(BigInteger, nullable=False)

    __table_args__ = (
        Index("ix_finance_reviews_user_created", "user_id", "created_at"),
    )


class MerchantCategory(Base):
    """Remembered category for a store that was not covered by a built-in rule."""
    __tablename__ = "merchant_categories"

    merchant_key = Column(Text, primary_key=True)
    category = Column(Text, nullable=False)


class AccountReview(Base):
    """User decision for an account the bank stopped returning.

    review_state is 'missing' until the user answers, then 'inactive' if they
    keep the account without a replacement. Rows are removed when the bank
    returns the account again.
    """
    __tablename__ = "account_reviews"

    account_pk = Column(UUID(as_uuid=True), primary_key=True)
    review_state = Column(Text, nullable=False)


class Balance(Base):
    """Account balance snapshot."""
    __tablename__ = "balances"
    
    id = Column(BigInteger, primary_key=True)
    account_pk = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    as_of = Column(DateTime, nullable=False, default=datetime.utcnow)
    current = Column(Numeric(20, 2))
    available = Column(Numeric(20, 2))
    credit_limit = Column(Numeric(20, 2))
    
    account = relationship("Account", back_populates="balances")
    
    __table_args__ = (
        Index("ix_balances_account_as_of", "account_pk", "as_of"),
    )


class AccountLiability(Base):
    """Credit card (and other liability) details from Plaid Liabilities API.
    One row per account; updated when we sync liabilities."""
    __tablename__ = "account_liabilities"
    
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    account_pk = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False, unique=True)
    last_statement_balance = Column(Numeric(20, 2), nullable=True)
    last_statement_issue_date = Column(Date, nullable=True)
    next_payment_due_date = Column(Date, nullable=True)
    minimum_payment_amount = Column(Numeric(20, 2), nullable=True)
    last_payment_amount = Column(Numeric(20, 2), nullable=True)
    last_payment_date = Column(Date, nullable=True)
    is_overdue = Column(Boolean, nullable=True)
    as_of = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    account = relationship("Account", back_populates="liability", uselist=False)
    
    __table_args__ = (
        Index("ix_account_liabilities_account_pk", "account_pk"),
    )


class Transaction(Base):
    """Bank transaction."""
    __tablename__ = "txns"
    
    id = Column(BigInteger, primary_key=True)
    account_pk = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    provider_transaction_id = Column(Text, nullable=False)
    posted_at = Column(DateTime)
    pending_at = Column(DateTime)
    amount = Column(Numeric(20, 2), nullable=False)
    currency = Column(Text, default="USD")
    merchant = Column(Text)
    merchant_normalized = Column(Text)
    category = Column(Text)
    is_pending = Column(Boolean, default=False, nullable=False)
    is_removed = Column(Boolean, default=False, nullable=False)
    transfer_group_id = Column(UUID(as_uuid=True))
    trip_id = Column(UUID(as_uuid=True), ForeignKey("trips.id"), nullable=True, index=True)  # Link to trip if part of a trip
    city = Column(Text, nullable=True)  # City where transaction occurred
    state = Column(Text, nullable=True)  # State where transaction occurred
    country = Column(Text, nullable=True)  # Country where transaction occurred
    is_online = Column(Boolean, nullable=True)  # True if transaction occurred online, False if in-store, None if unknown
    raw_json = Column(JSONB)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    account = relationship("Account", back_populates="transactions")
    trip = relationship("Trip", back_populates="transactions")
    
    __table_args__ = (
        UniqueConstraint("account_pk", "provider_transaction_id", name="uq_account_provider_txn"),
        Index("ix_txns_posted_at", "posted_at"),
        Index("ix_txns_merchant_normalized", "merchant_normalized"),
        Index("ix_txns_category", "category"),
    )


class Holding(Base):
    """Investment holding."""
    __tablename__ = "holdings"
    
    id = Column(BigInteger, primary_key=True)
    account_pk = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    as_of = Column(Date, nullable=False)
    symbol = Column(Text)
    asset_class = Column(Text)
    quantity = Column(Numeric(20, 6))
    price = Column(Numeric(20, 6))
    value = Column(Numeric(20, 2))
    cost_basis = Column(Numeric(20, 2))
    raw_json = Column(JSONB)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Live price fields
    live_price = Column(Numeric(20, 6))
    live_change = Column(Numeric(20, 6))
    live_change_percent = Column(Numeric(10, 4))
    live_value = Column(Numeric(20, 2))
    live_updated = Column(DateTime)
    market_state = Column(Text)
    price_source = Column(Text)
    
    account = relationship("Account", back_populates="holdings")
    
    __table_args__ = (
        Index("ix_holdings_account_as_of", "account_pk", "as_of"),
        Index("ix_holdings_symbol", "symbol"),
    )


class InvestmentTransaction(Base):
    """Investment transaction."""
    __tablename__ = "inv_txns"
    
    id = Column(BigInteger, primary_key=True)
    account_pk = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    provider_investment_transaction_id = Column(Text)
    symbol = Column(Text)
    txn_type = Column(Text)
    trade_date = Column(Date)
    settle_date = Column(Date)
    quantity = Column(Numeric(20, 6))
    price = Column(Numeric(20, 6))
    amount = Column(Numeric(20, 2))
    fees = Column(Numeric(20, 2))
    raw_json = Column(JSONB)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    account = relationship("Account", back_populates="investment_transactions")
    
    __table_args__ = (
        Index("ix_inv_txns_trade_date", "trade_date"),
        Index("ix_inv_txns_symbol", "symbol"),
    )


class RecurringItem(Base):
    """Recurring transaction pattern."""
    __tablename__ = "recurring"
    
    id = Column(BigInteger, primary_key=True)
    account_pk = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    merchant = Column(Text)
    cadence = Column(Text)  # monthly, weekly, etc
    median_amount = Column(Numeric(20, 2))
    next_expected_on = Column(Date)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    account = relationship("Account", back_populates="recurring_items")


class SubscriptionState(Base):
    """User-confirmed subscription state per merchant."""
    __tablename__ = "subscription_states"
    
    id = Column(BigInteger, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    merchant_normalized = Column(Text, nullable=False)
    
    # active | ended
    status = Column(Text, nullable=False, default="active")
    
    # The cadence detected by our heuristic at the time we asked
    detected_cadence = Column(Text, nullable=True)
    
    # User-provided cadence (when they say it's active)
    user_cadence = Column(Text, nullable=True)
    
    # If cadence mismatched, we store what user selected for confirmation copy
    proposed_cadence = Column(Text, nullable=True)
    
    # Workflow stage:
    # - null: no pending review
    # - need_cadence: user said active, ask cadence
    # - confirm_end_user_inactive: user said not active, confirm end
    # - confirm_end_cadence_mismatch: cadence differs, confirm end
    review_state = Column(Text, nullable=True)
    
    # Suppress re-prompts until this time (e.g., "check again in a month")
    next_check_at = Column(DateTime, nullable=True)
    
    ended_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (
        UniqueConstraint("user_id", "merchant_normalized", name="uq_subscription_state_user_merchant"),
        Index("ix_subscription_states_user_merchant", "user_id", "merchant_normalized"),
    )


class EventLog(Base):
    """Event log for observability."""
    __tablename__ = "event_log"
    
    id = Column(BigInteger, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    item_id = Column(UUID(as_uuid=True), ForeignKey("items.id"))
    event = Column(Text, nullable=False)
    payload = Column(JSONB)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    __table_args__ = (
        Index("ix_event_log_created_at", "created_at"),
        Index("ix_event_log_event", "event"),
    )


class Property(Base):
    """Property model for real estate tracking."""
    __tablename__ = "properties"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    address = Column(Text, nullable=False)
    city = Column(Text)
    state = Column(Text)
    zip_code = Column(Text)
    current_value = Column(Numeric(12, 2))  # Current estimated value
    zestimate = Column(Numeric(12, 2))  # Zillow's estimate
    rent_estimate = Column(Numeric(12, 2))  # Rental value estimate
    property_type = Column(Text)  # Single family, condo, etc.
    bedrooms = Column(BigInteger)
    bathrooms = Column(Numeric(3, 1))
    square_feet = Column(BigInteger)
    lot_size = Column(Numeric(12, 2))  # Lot size in square feet
    year_built = Column(BigInteger)
    last_sold_date = Column(Date)
    last_sold_price = Column(Numeric(12, 2))
    mortgage_balance = Column(Numeric(12, 2))  # Outstanding mortgage balance
    mortgage_account_id = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=True)  # Linked mortgage account
    price_history = Column(JSON)  # JSON array of price history
    zillow_id = Column(Text)  # Zillow property ID. Unique per user, see __table_args__.
    zillow_url = Column(Text)  # Zillow property URL
    last_updated = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    user = relationship("User", back_populates="properties")
    mortgage_account = relationship("Account", back_populates="properties")
    
    __table_args__ = (
        # Per user, so two people can track the same home and neither learns
        # from an error that someone else already has that address.
        UniqueConstraint("user_id", "zillow_id", name="uq_properties_user_zillow"),
        Index("ix_properties_user_id", "user_id"),
        Index("ix_properties_address", "address"),
        Index("ix_properties_zillow_id", "zillow_id"),
    )


class Collaborator(Base):
    """Collaborator relationship model - allows users to share accounts."""
    __tablename__ = "collaborators"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)  # User who owns the collaboration
    collaborator_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)  # User who is the collaborator
    access_level = Column(Text, nullable=False, default='viewer')  # 'viewer' or 'editor'
    relationship_type = Column(Text, nullable=True)  # e.g., 'Spouse/Partner', 'Child', 'Parent', 'Sibling', 'Financial Advisor'
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    
    owner = relationship("User", foreign_keys=[owner_id], back_populates="owned_collaborations")
    collaborator = relationship("User", foreign_keys=[collaborator_id], back_populates="collaborator_relationships")
    
    __table_args__ = (
        UniqueConstraint("owner_id", "collaborator_id", name="uq_owner_collaborator"),
        Index("ix_collaborators_owner", "owner_id"),
        Index("ix_collaborators_collaborator", "collaborator_id"),
    )


class CollaborationInvitation(Base):
    """Pending collaboration invitation model."""
    __tablename__ = "collaboration_invitations"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    collaborator_email = Column(Text, nullable=False, index=True)  # Email of the invitee
    access_level = Column(Text, nullable=False, default='viewer')  # 'viewer' or 'editor'
    relationship_type = Column(Text, nullable=True)
    token = Column(Text, unique=True, nullable=False, index=True)  # Keyed hash of the link token (valid 1 day)
    code = Column(Text, unique=True, nullable=False, index=True)  # Keyed hash of the one-time code (valid 5 minutes)
    code_expires_at = Column(DateTime, nullable=False)  # Code expiration (5 minutes)
    token_expires_at = Column(DateTime, nullable=False)  # Token expiration (1 day)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    accepted_at = Column(DateTime, nullable=True)  # When invitation was accepted
    is_accepted = Column(Boolean, default=False, nullable=False)
    
    owner = relationship("User", foreign_keys=[owner_id])
    
    __table_args__ = (
        Index("ix_invitations_owner", "owner_id"),
        Index("ix_invitations_email", "collaborator_email"),
        Index("ix_invitations_token", "token"),
        Index("ix_invitations_code", "code"),
    )


class Trip(Base):
    """Model for tracking trips based on transaction locations."""
    __tablename__ = "trips"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    name = Column(Text, nullable=True)  # User-provided label/name for the trip (e.g., "Summer Vacation")
    location = Column(Text, nullable=False)  # Location where trip occurred (free-form text, e.g., "California", "New York, NY", "Hawaii")
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    is_confirmed = Column(Boolean, default=False, nullable=False)  # User confirmed this is a trip
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    user = relationship("User")
    transactions = relationship("Transaction", back_populates="trip")
    
    __table_args__ = (
        Index("ix_trips_user_location", "user_id", "location"),
        Index("ix_trips_dates", "start_date", "end_date"),
    )

