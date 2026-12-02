# Architecture Documentation

Technical architecture details for BeeWise.

## System Overview

```
┌─────────────┐
│   Browser   │
│  (Next.js)  │
└──────┬──────┘
       │ HTTP/REST
       ▼
┌─────────────┐       ┌─────────────┐
│   FastAPI   │◄─────►│  Plaid API  │
│   Backend   │       └─────────────┘
└──────┬──────┘
       │
       ├─────────────┬─────────────┐
       ▼             ▼             ▼
┌─────────┐   ┌──────────┐  ┌──────────┐
│PostgreSQL│   │  Redis   │  │  Celery  │
│   DB    │   │  Cache   │  │  Worker  │
└─────────┘   └──────────┘  └──────────┘
```

## Backend Components

### 1. FastAPI Application

**Location**: `backend/app/main.py`

**Responsibilities**:
- HTTP API endpoints
- Request validation (Pydantic)
- Authentication middleware
- CORS configuration
- Route organization

**Key Routes**:
- `/auth/*` - Authentication
- `/link/*` - Plaid Link flow
- `/sync/*` - Data synchronization
- `/accounts`, `/transactions`, `/holdings` - Data access
- `/webhooks/plaid` - Webhook handling
- `/exports/*` - CSV downloads

### 2. Database Layer

**ORM**: SQLAlchemy 2.0

**Key Models** (`backend/app/models.py`):

```python
User
  ├── Item (1:N)
       ├── Account (1:N)
            ├── Balance (1:N)
            ├── Transaction (1:N)
            ├── Holding (1:N)
            ├── InvestmentTransaction (1:N)
            └── RecurringItem (1:N)
```

**Unique Constraints**:
- `items`: (user_id, institution_id)
- `accounts`: (item_id, provider_account_id)
- `accounts`: (institution_id, persistent_account_id)
- `transactions`: (account_pk, provider_transaction_id)

### 3. Plaid Integration

**Location**: `backend/app/plaid_client.py`

**Wrapper Methods**:
- `create_link_token()` - Initialize Link
- `exchange_public_token()` - Get access token
- `sync_transactions()` - /transactions/sync loop
- `get_holdings()` - Investment holdings
- `get_investment_transactions()` - Investment txns
- `remove_item()` - Disconnect

**Configuration**:
- Environment-based (sandbox/development/production)
- Products: Transactions + Investments
- Webhook URL configured per environment

### 4. Sync Services

#### Transaction Sync (`transaction_sync.py`)

**Algorithm**:
```python
while has_more:
    response = plaid.sync_transactions(cursor)
    
    for txn in response.added:
        upsert_transaction(txn)
    
    for txn in response.modified:
        upsert_transaction(txn)
    
    for removed_id in response.removed:
        mark_removed(removed_id)
    
    cursor = response.next_cursor
    has_more = response.has_more

update_item_cursor(cursor)
```

**Features**:
- Idempotent upserts
- Merchant normalization
- Amount signing (expenses negative)
- Pending→Posted merge handling

#### Investment Sync (`investment_sync.py`)

**Process**:
1. Get holdings snapshot → upsert by (account, symbol, date)
2. Get investment transactions (last 90 days)
3. Merge security metadata (symbols, names)
4. Calculate portfolio totals

### 5. Duplicate Prevention

**Location**: `backend/app/services/duplicate_guard.py`

**Checks**:
1. **Item-level**: Query existing (user_id, institution_id)
2. **Account-level**: 
   - First try persistent_account_id
   - Fallback to (mask, name) match
3. **Pre-exchange validation**: Check metadata before token exchange

**Response**: 409 Conflict with error details + suggested action

### 6. Security

**Encryption** (`security.py`):
- Access tokens encrypted with Fernet (AES-128-CBC)
- Encryption key from environment (base64)
- Decrypt only when needed for API calls

**Authentication**:
- JWT tokens (HS256)
- 30-minute access tokens with a rotating refresh token (sessions end 7 days after sign-in)
- Revoked on sign-out through `users.token_version`
- Stored in sessionStorage (frontend)
- Bearer token in Authorization header

**Authorization**:
- All queries filtered by user_id
- Items/Accounts verified per-user
- No cross-user access possible

### 7. Worker Queue

**Technology**: Celery + Redis

**Tasks** (`worker.py`):
- `sync_transactions_task(item_id, backfill_days)`
- `sync_investments_task(item_id, force_refresh)`

**Queue Strategy**:
- One queue per Item (future: rate limiting)
- Serialized execution per Item
- Timeout: 5 minutes

**Webhook Integration**:
- Webhook → enqueue task → async processing
- Prevents timeout on large syncs

### 8. Insights Engine

**Location**: `backend/app/services/insights.py`

**Calculations**:

**Cashflow** (period):
```sql
income = SUM(amount) WHERE amount > 0 AND posted_at IN period
expenses = SUM(ABS(amount)) WHERE amount < 0 AND posted_at IN period
net = income - expenses
```

**Runway** (months):
```python
if avg_monthly_net >= 0:
    return None  # positive cashflow
else:
    return liquid_balance / abs(avg_monthly_net)
```

**Total Cash**:
```sql
SELECT SUM(current) 
FROM balances 
WHERE (account_pk, as_of) IN (
    SELECT account_pk, MAX(as_of) 
    GROUP BY account_pk
)
AND account.type IN ('depository', 'credit')
```

**Total Investments**:
```sql
SELECT SUM(value) 
FROM holdings 
WHERE (account_pk, as_of) IN latest snapshot
```

## Frontend Components

### 1. App Structure

**Framework**: Next.js 16 (App Router)

**Directory Layout**:
```
frontend/
├── app/
│   ├── page.tsx              # Overview
│   ├── accounts/page.tsx     # Accounts list
│   ├── activity/page.tsx     # Transactions
│   ├── investments/page.tsx  # Holdings
│   └── settings/page.tsx     # Settings
├── components/
│   ├── Navigation.tsx        # Top nav
│   ├── PlaidLink.tsx         # Link flow
│   └── OverviewDashboard.tsx # Dashboard cards
└── lib/
    ├── api.ts                # API client
    └── utils.ts              # Formatters
```

### 2. API Client

**Location**: `frontend/lib/api.ts`

**Features**:
- **Backend-agnostic**: Works with any REST backend [[memory:5380081]]
- Token management (sessionStorage)
- Automatic headers (Authorization, Content-Type)
- Error handling with typed responses
- Export URL generation

**Methods**:
- Auth: `login()`, `getToken()`
- Link: `createLinkToken()`, `exchangePublicToken()`
- Sync: `syncTransactions()`, `syncInvestments()`
- Read: `getOverview()`, `getAccounts()`, `getTransactions()`, etc.
- Export: `getExportUrl(type)`

### 3. Plaid Link Integration

**Component**: `PlaidLink.tsx`

**Flow**:
1. Click "Connect Account"
2. Call `api.createLinkToken()` → get link_token
3. Initialize Plaid Link with token
4. User completes Link
5. `onSuccess(publicToken, metadata)` fired
6. Call `api.exchangePublicToken()`
7. Backend validates + creates Item
8. Callback `onSuccess()` → reload data

**Props**:
- `onSuccess?: () => void` - Callback after exchange
- `onExit?: () => void` - User closed Link

### 4. State Management

**Strategy**: Local component state (useState)

**Future**: Consider Zustand/Jotai for:
- Global auth state
- Accounts list cache
- Real-time updates

### 5. Styling

**Framework**: Tailwind CSS

**Custom Classes**:
- `.card` - White card with shadow
- `.btn-primary` - Yellow/gold button
- `.btn-secondary` - Gray button

**Theme**:
- Primary: `#FFD700` (gold/yellow)
- Secondary: `#FFA500` (orange)
- Neutral: Tailwind grays

## Data Flow

### Link Flow

```
User           Frontend         Backend         Plaid
  │               │               │              │
  ├─Click Connect─►               │              │
  │               ├─POST /link/token────►       │
  │               │◄────link_token──────┤       │
  │               ├────────Open Link────────────►│
  │               │                              │
  │◄──Complete────┤◄────onSuccess(token)────────┤
  │               │                              │
  │               ├─POST /link/exchange──►       │
  │               │   {public_token, metadata}   │
  │               │                              │
  │               │  [Duplicate Guard Check]     │
  │               │                              │
  │               │◄──────┤                      │
  │               │       ├─POST /token_exchange─►
  │               │       │◄────access_token─────┤
  │               │       │                      │
  │               │       ├──Encrypt & Store     │
  │               │       ├──Create Item         │
  │               │       └──Create Accounts     │
  │               │                              │
  │               │◄───{item_id, count}─────┤   │
  │◄──Success─────┤                          │   │
```

### Transaction Sync Flow

```
User/Webhook    Backend         Celery Worker    Plaid
    │              │                  │            │
    ├─POST /sync───►                  │            │
    │              ├──Enqueue Task────►            │
    │              │                  │            │
    │◄───Accepted──┤                  │            │
    │              │                  │            │
    │              │    while has_more:           │
    │              │                  ├─GET /sync──►
    │              │                  │◄──txns─────┤
    │              │                  │            │
    │              │                  ├──Upsert DB │
    │              │                  │            │
    │              │◄────Complete─────┤            │
    │              │                  │            │
    │              └──Update cursor   │            │
```

## Database Schema

### Tables

**users**
- `id` (UUID, PK)
- `email` (TEXT, UNIQUE)
- `name` (TEXT)

**items**
- `id` (UUID, PK)
- `user_id` (UUID, FK → users)
- `institution_id` (TEXT)
- `access_token_enc` (BYTEA) - encrypted
- `cursor` (TEXT) - for /transactions/sync
- `status` (TEXT) - active/removed
- `created_at`, `last_sync_at`

**accounts**
- `id` (UUID, PK)
- `item_id` (UUID, FK → items)
- `provider_account_id` (TEXT) - Plaid account_id
- `institution_id` (TEXT)
- `name`, `mask`, `type`, `subtype`
- `persistent_account_id` (TEXT)
- `is_active` (BOOLEAN)
- `currency` (TEXT)

**txns** (transactions)
- `id` (BIGSERIAL, PK)
- `account_pk` (UUID, FK → accounts)
- `provider_transaction_id` (TEXT)
- `posted_at`, `pending_at` (TIMESTAMPTZ)
- `amount` (NUMERIC)
- `merchant`, `merchant_normalized`
- `category`
- `is_pending`, `is_removed`
- `transfer_group_id` (UUID)
- `raw_json` (JSONB)

**holdings**
- `id` (BIGSERIAL, PK)
- `account_pk` (UUID, FK)
- `as_of` (DATE)
- `symbol`, `asset_class`
- `quantity`, `price`, `value`, `cost_basis`

**inv_txns** (investment_transactions)
- `id` (BIGSERIAL, PK)
- `account_pk` (UUID, FK)
- `symbol`, `txn_type`
- `trade_date`, `settle_date`
- `quantity`, `price`, `amount`, `fees`

**event_log**
- `id` (BIGSERIAL, PK)
- `user_id` (UUID, FK)
- `item_id` (UUID, FK)
- `event` (TEXT)
- `payload` (JSONB)
- `created_at` (TIMESTAMPTZ)

### Indexes

- `txns(posted_at)` - date range queries
- `txns(merchant_normalized)` - merchant filter
- `holdings(as_of)` - latest snapshot
- `inv_txns(trade_date)` - date range
- `event_log(created_at, event)` - observability

## Deployment Architecture

### Development

```
localhost:3000 (Next.js)
     │
     ▼
localhost:8000 (FastAPI)
     │
     ├─► localhost:5432 (PostgreSQL)
     └─► localhost:6379 (Redis)
```

### Production

```
           ┌──────────────┐
           │   Vercel     │
           │  (Frontend)  │
           └──────┬───────┘
                  │ HTTPS
                  ▼
           ┌──────────────┐
           │  AWS ALB     │
           │  (SSL Term)  │
           └──────┬───────┘
                  │
      ┌───────────┴────────────┐
      ▼                        ▼
┌──────────┐            ┌──────────┐
│ ECS Task │            │ ECS Task │
│ FastAPI  │            │ Celery   │
└────┬─────┘            └────┬─────┘
     │                       │
     └───────────┬───────────┘
                 │
     ┌───────────┼───────────┐
     ▼           ▼           ▼
┌─────────┐ ┌──────────┐ ┌──────────┐
│RDS      │ │ElastiCache│ │Secrets   │
│Postgres │ │  Redis   │ │ Manager  │
└─────────┘ └──────────┘ └──────────┘
```

## Security Considerations

### Threat Model

**Threats**:
1. Unauthorized access to financial data
2. Access token theft
3. SQL injection
4. CSRF attacks
5. XSS attacks

**Mitigations**:
1. JWT authentication + per-user filtering
2. Tokens encrypted at rest, HTTPS in transit
3. SQLAlchemy ORM (parameterized queries)
4. CORS configuration + SameSite cookies
5. React escapes by default + CSP headers

### Best Practices

- ✅ Secrets in environment variables
- ✅ No tokens in logs
- ✅ Account masks in UI (not full numbers)
- ✅ Rate limiting on API (TODO)
- ✅ Webhook signature verification (TODO)
- ✅ Input validation (Pydantic schemas)
- ✅ HTTPS only in production

## Scalability

### Current Limits

- Single backend instance
- Synchronous sync operations
- In-memory session state

### Scale Strategy

**10-100 users**:
- Current architecture sufficient
- Vertical scaling (larger DB)

**100-1K users**:
- Add load balancer
- Horizontal backend scaling (stateless)
- Redis for session state
- Celery workers (3-5)

**1K-10K users**:
- Database read replicas
- CDN for frontend
- Queue per Item + rate limiting
- Webhook dedupe (Redis)
- Monitoring (DataDog/NewRelic)

**10K+ users**:
- Microservices (sync, webhooks, API)
- Event streaming (Kafka)
- Caching layer (Redis Cluster)
- Multi-region deployment

## Observability

### Logging

**Backend**: Python logging module
- INFO: API requests, sync start/complete
- ERROR: Exceptions, Plaid errors
- DEBUG: SQL queries (dev only)

**Event Log**:
- All user actions stored in `event_log`
- Queryable for analytics
- Audit trail

### Metrics (Future)

- Request latency (p50, p95, p99)
- Sync duration by Item
- Error rates by endpoint
- Active Items count
- Webhook backlog depth

### Monitoring (Future)

- Health check endpoint: `/health`
- Database connection pool
- Redis connection status
- Celery queue length
- Plaid API latency

## Testing Strategy

### Unit Tests

- Services: duplicate_guard, transaction_sync, insights
- Utilities: merchant normalization, amount signing
- Models: unique constraints

### Integration Tests

- Plaid API calls (Sandbox)
- Database operations
- End-to-end sync flow

### Manual Testing

- See [testing.md](testing.md) for scenarios
- Plaid Sandbox accounts
- CSV export validation

## Future Enhancements

### Phase 2

- [ ] Alerts system (low balance, large txn)
- [ ] Recurring transaction detection
- [ ] Transfer identification & linking
- [ ] Detailed P/L calculations
- [ ] Projections/forecasting

### Phase 3

- [ ] Budget tracking
- [ ] Multi-currency support
- [ ] Tax form generation (1099-DIV, etc)
- [ ] Mobile apps (React Native)
- [ ] Real-time price feeds
- [ ] AI-powered categorization

### Infrastructure

- [ ] Docker images
- [ ] CI/CD pipeline (GitHub Actions)
- [ ] Automated tests
- [ ] Database backups (automated)
- [ ] Disaster recovery plan
- [ ] Multi-region replication

## References

- [Plaid API Docs](https://plaid.com/docs/)
- [FastAPI Docs](https://fastapi.tiangolo.com/)
- [Next.js Docs](https://nextjs.org/docs)
- [SQLAlchemy Docs](https://docs.sqlalchemy.org/)

