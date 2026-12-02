"""Pydantic schemas for API requests/responses."""
from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator
from typing import Optional, List, Literal
from datetime import datetime, date
from decimal import Decimal
from uuid import UUID


def normalize_email(value: str) -> str:
    """One spelling per address: accounts and admin rights are keyed on email,
    so Boss@Example.com and boss@example.com must be the same account."""
    return value.strip().lower()


class _LowercaseEmail(BaseModel):
    @field_validator("email", check_fields=False)
    @classmethod
    def _lowercase_email(cls, value: str) -> str:
        return normalize_email(value)


# Auth schemas
class UserCreate(_LowercaseEmail):
    email: EmailStr
    name: Optional[str] = Field(None, max_length=80)
    password: str = Field(min_length=8, max_length=128)


class UserLogin(_LowercaseEmail):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: UUID
    email: str
    name: Optional[str]
    first_name: Optional[str]
    tier: str
    # False for accounts that only sign in with Google.
    has_password: bool = False
    city: Optional[str] = None
    zipcode: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: Optional[int] = None  # seconds until the access token expires
    refresh_token: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=512)


class LogoutRequest(BaseModel):
    # True (the default) signs the user out on every device. False ends only the
    # session that owns refresh_token; other devices carry on after a silent refresh.
    all_sessions: bool = True
    refresh_token: Optional[str] = Field(default=None, max_length=512)


class RegistrationPending(BaseModel):
    """Answer to sign-up: nothing is signed in until the emailed link is confirmed."""
    verification_required: bool = True
    # False when the server has no email settings; the link is in its log instead.
    email_sent: bool


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=512)
    password: str = Field(min_length=1, max_length=128)


class SignInCodeExchange(BaseModel):
    code: str = Field(min_length=1, max_length=512)


# Link schemas
class LinkTokenRequest(BaseModel):
    user_id: Optional[UUID] = None
    update_mode: bool = False
    item_id: Optional[UUID] = None


class LinkTokenResponse(BaseModel):
    link_token: str
    expiration: str


class LinkExchangeRequest(BaseModel):
    public_token: str
    metadata: dict


class LinkExchangeResponse(BaseModel):
    item_id: UUID
    accounts_count: int


# Account schemas
class AccountResponse(BaseModel):
    id: UUID
    item_id: UUID
    institution_id: str
    institution_name: Optional[str] = None
    institution_logo: Optional[str] = None  # Base64 encoded logo from Plaid
    name: Optional[str]
    account_holder_name: Optional[str]
    mask: Optional[str]
    type: Optional[str]
    subtype: Optional[str]
    is_active: bool
    review_state: Optional[str] = None
    currency: str
    current_balance: Optional[Decimal] = None
    available_balance: Optional[Decimal] = None
    last_sync_at: Optional[datetime] = None
    needs_relink: bool = False  # True if token cannot be decrypted
    is_owner: bool = True  # True if current user owns this account
    can_edit: bool = True  # True if current user can edit this account
    # Credit card statement / due date (from Plaid Liabilities; only for type=credit when available)
    statement_balance: Optional[Decimal] = None
    statement_issue_date: Optional[date] = None
    next_payment_due_date: Optional[date] = None
    minimum_payment_amount: Optional[Decimal] = None
    last_payment_amount: Optional[Decimal] = None
    last_payment_date: Optional[date] = None
    is_overdue: Optional[bool] = None
    model_config = ConfigDict(from_attributes=True)


class ReplacementMismatch(BaseModel):
    id: int
    side: Literal["old", "new"]
    posted_at: Optional[datetime] = None
    merchant: Optional[str] = None
    bank_description: Optional[str] = None
    amount: Decimal


class ReplacementPreview(BaseModel):
    old_account_id: UUID
    new_account_id: UUID
    old_mask: Optional[str] = None
    new_mask: Optional[str] = None
    old_name: Optional[str] = None
    new_name: Optional[str] = None
    overlap_charges: int
    only_old_charges: int
    only_new_charges: int
    oldest_only_old: Optional[date] = None
    needs_review: bool = False
    mismatches: List[ReplacementMismatch] = []


class MergeReplacementRequest(BaseModel):
    old_account_id: UUID
    new_account_id: UUID
    confirm_permanent: bool = False
    waived_transaction_ids: List[int] = []


# Transaction schemas
class TransactionResponse(BaseModel):
    id: int
    account_pk: UUID
    posted_at: Optional[datetime]
    pending_at: Optional[datetime] = None  # Authorized date (when transaction actually occurred)
    amount: Decimal
    merchant: Optional[str]
    merchant_normalized: Optional[str]
    category: Optional[str]
    is_pending: bool
    currency: str
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    is_online: Optional[bool] = None  # True if online, False if in-store, None if unknown
    trip_id: Optional[str] = None  # UUID of linked trip if part of a trip
    model_config = ConfigDict(from_attributes=True)


# Holdings schemas
class HoldingResponse(BaseModel):
    id: int
    account_pk: UUID
    as_of: date
    symbol: Optional[str]
    asset_class: Optional[str]
    quantity: Optional[Decimal]
    price: Optional[Decimal]
    value: Optional[Decimal]
    cost_basis: Optional[Decimal]
    model_config = ConfigDict(from_attributes=True)


class InvestmentTransactionResponse(BaseModel):
    id: int
    account_pk: UUID
    symbol: Optional[str]
    txn_type: Optional[str]
    trade_date: Optional[date]
    settle_date: Optional[date]
    quantity: Optional[Decimal]
    price: Optional[Decimal]
    amount: Optional[Decimal]
    fees: Optional[Decimal]
    model_config = ConfigDict(from_attributes=True)


# Sync schemas
class SyncRequest(BaseModel):
    item_id: UUID
    # Plaid keeps at most two years of history, so a larger value only costs API calls.
    backfill_days: Optional[int] = Field(default=90, ge=0, le=730)
    force_refresh: bool = False


class SyncResponse(BaseModel):
    item_id: UUID
    added: int
    modified: int
    removed: int
    duration_ms: int


# Overview schemas
class CashflowSummary(BaseModel):
    period_days: int
    income: Decimal
    expenses: Decimal
    net: Decimal


class OverviewResponse(BaseModel):
    total_cash: Decimal
    total_investments: Decimal
    cashflow_30d: CashflowSummary
    cashflow_90d: CashflowSummary
    runway_months: Optional[float]
    unrealized_pl: Optional[Decimal]


class FinanceHealthResponse(BaseModel):
    assessment: str
    model: str


class FinanceReviewResponse(BaseModel):
    assessment: Optional[str] = None
    model: Optional[str] = None
    created_at: Optional[datetime] = None


class FinanceChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class FinanceChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: List[FinanceChatTurn] = Field(default_factory=list, max_length=16)


class FinanceChatResponse(BaseModel):
    reply: str
    model: str


# Collaborator schemas
class CollaboratorRequest(_LowercaseEmail):
    email: EmailStr
    access_level: str = Field(default='viewer', description="Access level: 'viewer' or 'editor'")
    relationship_type: Optional[str] = Field(None, description="Relationship type: Spouse/Partner, Child, Parent, Sibling, Financial Advisor")


class CollaboratorResponse(BaseModel):
    id: UUID
    owner_id: UUID
    collaborator_id: UUID
    owner_email: str
    owner_name: Optional[str]
    owner_first_name: Optional[str]
    collaborator_email: str
    collaborator_name: Optional[str]
    collaborator_first_name: Optional[str]
    access_level: str
    relationship_type: Optional[str]
    created_at: datetime
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class UpdateAccessLevelRequest(BaseModel):
    access_level: str = Field(..., description="Access level: 'viewer' or 'editor'")


class UpdateRelationshipTypeRequest(BaseModel):
    relationship_type: Optional[str] = Field(None, description="Relationship type")


class CollaborationInvitationResponse(BaseModel):
    id: UUID
    owner_id: UUID
    collaborator_email: str
    owner_email: str
    owner_name: Optional[str]
    owner_first_name: Optional[str]
    access_level: str
    relationship_type: Optional[str]
    created_at: datetime
    expires_at: datetime
    is_accepted: bool
    model_config = ConfigDict(from_attributes=True)


class AcceptInvitationRequest(BaseModel):
    code: Optional[str] = Field(None, description="One-time code (valid 5 minutes)")
    token: Optional[str] = Field(None, description="Invitation token (valid 1 day)")


class UpdateNameRequest(BaseModel):
    name: str = Field(..., max_length=80)


class UpdateFirstNameRequest(BaseModel):
    first_name: str = Field(..., max_length=80)


class UpdateLocationRequest(BaseModel):
    city: Optional[str] = None
    zipcode: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = Field(None, description="Country code (only 'US' allowed)")


class UpdateAccountHolderNameRequest(BaseModel):
    account_holder_name: str


class PotentialTripResponse(BaseModel):
    state: str
    start_date: str
    end_date: str
    transaction_count: int
    total_amount: float
    transaction_ids: List[int]


class TravelCategoryTransactionResponse(BaseModel):
    id: int
    merchant: Optional[str]
    category: Optional[str]
    amount: float
    posted_at: Optional[str]
    date: Optional[str]


class ConfirmTripRequest(BaseModel):
    name: Optional[str] = None  # Optional label/name for the trip
    location: Optional[str] = None  # Location where trip occurred (free-form text) - required if creating new trip
    start_date: Optional[date] = None  # Required if creating new trip
    end_date: Optional[date] = None  # Required if creating new trip
    transaction_ids: List[int]  # Should include the travel category transaction ID
    existing_trip_id: Optional[str] = None  # Optional: ID of existing trip to add transactions to


class UpdateTripRequest(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None


class TripResponse(BaseModel):
    id: str
    name: Optional[str] = None
    location: str
    start_date: str
    end_date: str
    transaction_count: int
    total_amount: float
    created_at: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class AvailableNameOption(BaseModel):
    name: str
    relationship_type: Optional[str] = None

