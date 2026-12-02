# Security

How BeeWise protects financial data, what is implemented today, and what you still need to do before running it for other people. Sections 1 to 16 describe the application's design; the last sections cover [keeping your own keys safe](#keeping-your-own-keys-safe) and [what to do if a credential is exposed](#if-a-credential-is-exposed).

Plaid webhook signature verification (section 5.2) is implemented. Rate limiting (section 9.2) covers sign-in, sign-up, sync and the webhook; other endpoints are not limited yet.

---

## Summary

BeeWise implements a multi-layered security architecture designed to protect sensitive financial data at rest and in transit. The system uses industry-standard encryption, authentication, and authorization mechanisms to ensure user data privacy and compliance with financial data protection regulations.

### Security Principles

1. **Defense in Depth**: Multiple security layers protect against various attack vectors
2. **Least Privilege**: Users and services only access data they need
3. **Zero Trust**: All requests are authenticated and authorized
4. **Data Isolation**: Per-user encryption ensures user data separation
5. **Auditability**: All security events are logged

---

## 1. Authentication & Authorization

### 1.1 User Authentication

**Method**: JWT (JSON Web Tokens) with Google OAuth

**Flow**:
```
User → Google OAuth → JWT Token → Backend API
```

**Implementation**:
- **OAuth Provider**: Google OAuth 2.0
- **Token Type**: JWT (HS256 algorithm)
- **Token Storage**: Client-side (`sessionStorage` in the main app, `localStorage` in the admin app)
- **Access token expiry**: 30 minutes (`ACCESS_TOKEN_MINUTES`). Carries `iss`, `aud`, `iat` and the user's `token_version`.
- **Refresh token**: random, stored only as a SHA-256 hash, replaced on every use. The session ends 7 days after sign-in (`REFRESH_TOKEN_DAYS`). Replaying a used refresh token ends that session.
- **Sign-out**: `POST /auth/logout` bumps `users.token_version` and revokes refresh tokens, so tokens stop working on the server, not only in the browser.
- **Inactive users**: rejected on every request, on sign-in and on refresh.
- **Google sign-in**: uses a `state` value and PKCE held in a 10 minute HttpOnly cookie, requires `email_verified`, matches returning users by Google account id, and returns a 60 second single-use code that the frontend exchanges by POST. No token is ever placed in a URL.
- **Token Secret**: `JWT_SECRET` (environment variable)

**Security Features**:
- ✅ Tokens signed with HMAC-SHA256
- ✅ Automatic expiration
- ✅ Stateless authentication (no server-side session storage)
- ✅ Token validation on every request

**Code Location**: `backend/app/routers/auth.py`, `backend/app/security.py`

---

### 1.2 API Authorization

**Method**: JWT-based authorization middleware

**Implementation**:
```python
@router.get("/accounts")
def get_accounts(current_user: User = Depends(get_current_user)):
    # Only authenticated users can access
    # current_user is automatically filtered by user_id
```

**Protection Levels**:
1. **Public Endpoints**: No authentication required
   - `/health`, `/docs`, `/openapi.json`

2. **Authenticated Endpoints**: Require valid JWT
   - All `/accounts`, `/transactions`, `/investments` endpoints
   - User can only access their own data

3. **Admin Endpoints**: Require a valid JWT for an email listed in `ADMIN_EMAILS`
   - Everything under `/admin` (`backend/app/routers/admin.py`)
   - There is no built-in admin address. If `ADMIN_EMAILS` is empty, nobody is an admin.

**Signing in**:
- `POST /auth/register` creates an account with an email and a password of at least 8 characters.
- `POST /auth/login` checks the email and password. It never creates an account, and it answers a wrong password and an unknown email the same way.
- Passwords are stored only as salted scrypt hashes (`hash_password` and `verify_password` in `backend/app/security.py`).
- An account that has no password (created before passwords existed, or created through Google) cannot sign in by email until its owner sets one from the backend folder: `python3 scripts/set_password.py you@example.com`.

**Security Features**:
- ✅ All sensitive endpoints require JWT
- ✅ User ID extracted from JWT token
- ✅ Database queries automatically filtered by `user_id`
- ✅ No cross-user data access possible

**Code Location**: `backend/app/routers/auth.py` (get_current_user)

---

## 2. Data Encryption

### 2.1 Per-User Encryption (Primary)

**Purpose**: Encrypt Plaid access tokens with user-specific keys

**Algorithm**: Fernet (AES-128-CBC + HMAC-SHA256)

**Key Derivation**: PBKDF2-HMAC-SHA256
- **Master Key**: Application-level secret (from `.env`)
- **Salt**: User UUID (deterministic per user)
- **Iterations**: 100,000 (prevents brute force)
- **Key Length**: 32 bytes (256 bits)

**How It Works**:
```python
# Encryption
user_key = derive_key(master_key, user_id)
encrypted = Fernet(user_key).encrypt(plaid_token)

# Decryption
user_key = derive_key(master_key, user_id)
decrypted = Fernet(user_key).decrypt(encrypted)
```

**Security Benefits**:
- ✅ **User Isolation**: Each user has unique encryption key
- ✅ **Data Separation**: User A cannot decrypt User B's data
- ✅ **Compliance**: Meets GDPR, SOC 2 requirements for data isolation
- ✅ **Key Management**: One master key, many derived keys
- ✅ **Deterministic**: Same user always gets same key (no key storage needed)

**Storage**:
- **Encrypted Data**: PostgreSQL `items.access_token_enc` (LargeBinary)
- **Master Key**: `ENCRYPTION_KEY` in `.env` (never in code/database)
- **User Keys**: Derived at runtime (never stored)

**Code Location**: `backend/app/security.py` (Encryption class)

---

### 2.2 Encryption at Rest

**Database Encryption**:
- **PostgreSQL**: Encrypted connections (TLS)
- **Sensitive Fields**: Encrypted before storage
  - `items.access_token_enc`: Plaid access tokens (per-user encrypted)
  - `users.password`: Not stored (OAuth only)

**File System Encryption**:
- **Environment Files**: `.env` files excluded from git
- **Logs**: May contain sensitive data (excluded from git)
- **Backups**: Should be encrypted

---

### 2.3 Encryption in Transit

**HTTPS/TLS**:
- **Frontend → Backend**: HTTPS required in production
- **Backend → Plaid API**: TLS 1.2+ (enforced by Plaid SDK)
- **Backend → Database**: TLS recommended for production

**Certificate Management**:
- Production: Use valid SSL certificates (Let's Encrypt, AWS ACM, etc.)
- Development: Self-signed certificates acceptable

---

## 3. Data Access Controls

### 3.1 Database-Level Isolation

**Row-Level Security**:
```python
# All queries automatically filtered by user_id
accounts = db.query(Account).join(Item).filter(
    Item.user_id == current_user.id,
    Account.is_active == True
).all()
```

**Security Features**:
- ✅ All queries include `user_id` filter
- ✅ No raw SQL queries (prevents SQL injection)
- ✅ ORM-level protection (SQLAlchemy)
- ✅ Foreign key constraints enforce data integrity

**Code Location**: All router endpoints in `backend/app/routers/`

---

### 3.2 API-Level Access Control

**Request Validation**:
- JWT token required for sensitive endpoints
- User ID extracted from token (not from request body)
- Database queries filtered by authenticated user ID

**Input Validation**:
- Pydantic schemas validate all input
- Type checking prevents injection attacks
- Sanitization of user inputs

**Code Location**: `backend/app/schemas.py`, `backend/app/routers/`

---

## 4. Secrets Management

### 4.1 Environment Variables

**Storage**: `.env` files (excluded from git)

**Secrets**:
- `ENCRYPTION_KEY`: Master encryption key (32-byte Fernet key)
- `JWT_SECRET`: JWT signing secret (32-byte random string; the backend refuses to start with fewer than 32 bytes)
- `PLAID_CLIENT_ID`: Plaid API client ID
- `PLAID_SECRET`: Plaid API secret key
- `DATABASE_URL`: PostgreSQL connection string
- `GOOGLE_CLIENT_ID`: Google OAuth client ID
- `GOOGLE_CLIENT_SECRET`: Google OAuth secret

**Protection**:
- ✅ Listed in `.gitignore`
- ✅ Never committed to version control
- ✅ Template file (`.env.example`) has placeholders only
- ✅ File permissions: `600` (read/write owner only)

**Code Location**: `backend/.env`, `backend/.env.example`

---

### 4.2 Key Generation

**Tool**: `backend/scripts/generate_keys.py`

**Generates**:
- `ENCRYPTION_KEY`: Fernet key (base64-encoded)
- `JWT_SECRET`: URL-safe random token

**Security**:
- ✅ Cryptographically secure random generation
- ✅ Keys never logged or displayed after generation
- ✅ One-time generation per environment

---

## 5. Plaid Integration Security

### 5.1 Access Token Management

**Storage**: Encrypted in database (per-user encryption)

**Lifecycle**:
1. User links account via Plaid Link
2. Public token exchanged for access token
3. Access token encrypted with user-specific key
4. Encrypted token stored in database
5. Token decrypted only when needed for API calls

**Security Features**:
- ✅ Tokens never stored in plaintext
- ✅ Tokens encrypted per-user
- ✅ Tokens only decrypted in memory (never logged)
- ✅ Token rotation handled by Plaid webhooks

**Code Location**: `backend/app/routers/link.py`, `backend/app/services/transaction_sync.py`

---

### 5.2 Webhook Security

**Endpoint**: `/webhooks/plaid`

**Verification**:
- Every request must carry Plaid's `Plaid-Verification` header, an ES256-signed JWT
- The public key is fetched from Plaid's `/webhook_verification_key/get` and cached by key id for an hour; keys Plaid has expired are refused
- Only ES256 is accepted, the token must be less than 5 minutes old, and its `request_body_sha256` must match the SHA-256 of the raw body (compared in constant time)
- A request that fails any check gets `401` and is not logged and queues nothing. If Plaid cannot be reached for the key the answer is `503`, so Plaid retries

**Processing**:
- Bodies over 64 KB are refused
- Webhooks trigger background sync tasks
- Item ID mapping: Plaid `item_id` → Database `Item.id`
- The response is the same whether or not the item exists
- A repeat of the same webhook for the same item within 10 seconds is acknowledged and dropped
- All verified webhook events logged for audit

**Local testing**: an unsigned `curl` to the endpoint is refused. Use the Plaid sandbox (`/sandbox/item/fire_webhook`) with a public `PLAID_WEBHOOK_URL`, or the signed requests in `backend/tests/test_plaid_webhook_endpoint.py`.

**Code Location**: `backend/app/routers/webhooks.py`, `backend/app/services/plaid_webhook_verification.py`

---

## 6. Background Job Security

### 6.1 Celery Worker Security

**Queue**: Redis (isolated database)

**Tasks**:
- `sync_transactions_task`: Syncs transactions for an Item
- `sync_investments_task`: Syncs investments for an Item
- `periodic_sync_all_items_task`: Periodic sync for all active items

**Security Features**:
- ✅ Tasks run with database session (user context)
- ✅ Item access verified before processing
- ✅ Errors logged but not exposed to users
- ✅ Task timeouts prevent resource exhaustion

**Code Location**: `backend/app/worker.py`

---

### 6.2 Task Isolation

**User Context**:
- Tasks receive `item_id` (UUID)
- Item ownership verified before processing
- No direct user data in task parameters

**Error Handling**:
- Exceptions caught and logged
- Sensitive data never in error messages
- Failed tasks retried with exponential backoff

---

## 7. Logging & Auditing

### 7.1 Security Event Logging

**Events Logged**:
- User authentication (login/logout)
- Account linking (Item creation)
- Account removal (Item deletion)
- Sync operations (transaction/investment syncs)
- Webhook events (Plaid webhooks)
- API errors (authentication failures, validation errors)

**Storage**: PostgreSQL `event_log` table

**Fields**:
- `user_id`: User who triggered event
- `event`: Event type (e.g., "item_created", "transaction_sync")
- `payload`: Event details (JSON)
- `created_at`: Timestamp

**Code Location**: `backend/app/models.py` (EventLog), various routers

---

### 7.2 Audit Trail

**What's Audited**:
- ✅ All authentication attempts
- ✅ All data access (via user_id in queries)
- ✅ All data modifications (Item/Account creation/deletion)
- ✅ All sync operations
- ✅ All webhook events

**Retention**: Indefinite (can be configured for compliance)

---

## 8. Input Validation & Sanitization

### 8.1 API Input Validation

**Method**: Pydantic schemas

**Validation**:
- Type checking (UUID, string, integer, etc.)
- Format validation (email, date, etc.)
- Range validation (amounts, dates)
- Required field validation

**Example**:
```python
class PropertyCreate(BaseModel):
    address: str  # Required
    zillow_id: Optional[str] = None
    estimated_value: Optional[float] = None
    # Pydantic validates types and constraints
```

**Code Location**: `backend/app/schemas.py`

---

### 8.2 SQL Injection Prevention

**Method**: SQLAlchemy ORM (parameterized queries)

**Protection**:
- ✅ No raw SQL queries
- ✅ All queries use ORM (parameterized)
- ✅ User input never directly in SQL
- ✅ Type-safe query building

**Code Location**: All database queries use SQLAlchemy ORM

---

### 8.3 XSS Prevention

**Frontend**: React (automatic escaping)

**Backend**: JSON responses (no HTML rendering)

**Protection**:
- ✅ All user input escaped in frontend
- ✅ No HTML rendering from user data
- ✅ Content Security Policy (CSP) headers (recommended)

---

## 9. Network Security

### 9.1 CORS Configuration

**Current**: Allows the local frontends (`localhost:3000`, `localhost:3001`) and LAN addresses for development

**Production Recommendations**:
```python
# Allow only specific origins
origins = [
    "https://beewise.com",
    "https://www.beewise.com",
]
```

**Code Location**: `backend/app/main.py`

---

### 9.2 Rate Limiting

**Current**: a route dependency (`rate_limit` in `backend/app/rate_limit.py`) on the endpoints below. Over the limit the API answers `429` with a `Retry-After` header.

| Endpoints | Limit | Counted per |
|---|---|---|
| `POST /auth/login`, `POST /auth/register` (shared) | 5 per minute | caller address |
| `POST /sync/transactions`, `POST /sync/investments` (shared) | 10 per minute | signed-in user |
| `POST /webhooks/plaid` | 120 per minute | caller address |

- Counts are kept in Redis (`REDIS_URL`) so all API processes share them. If Redis is unreachable the API counts in its own process instead, so the limits stay on
- `X-Forwarded-For` is ignored, because any caller can set it. Behind a reverse proxy, start uvicorn with `--proxy-headers --forwarded-allow-ips <proxy address>` so limits apply to the real client
- `backfill_days` on `/sync/transactions` is capped at 730
- `RATE_LIMIT_ENABLED=false` in `backend/.env` switches the limits off

**Not yet limited**: the other endpoints, including finance chat, property refresh and collaborator invitations.

---

## 10. Compliance & Privacy

### 10.1 GDPR Compliance

**Data Minimization**:
- ✅ Only collect necessary data (email, name, financial data)
- ✅ No unnecessary personal information stored

**User Rights**:
- ✅ Data access: Users can view all their data via API
- ✅ Data deletion: Users can delete accounts (cascade deletes Items/Accounts)
- ✅ Data portability: Data exportable via API (future)

**Code Location**: `backend/app/routers/auth.py` (user deletion)

---

### 10.2 Data Retention

**Current**: Indefinite retention

**Recommended Policies**:
- Transaction data: 7 years (tax compliance)
- User accounts: Until deletion
- Event logs: Configurable retention period

---

### 10.3 Privacy by Design

**Principles**:
- ✅ Per-user encryption (data isolation)
- ✅ Minimal data collection
- ✅ Secure defaults
- ✅ User control over data

---

## 11. Security Monitoring

### 11.1 Error Monitoring

**Current**: Logging to files

**Recommended**: 
- Error tracking service (Sentry, Rollbar)
- Alerting on security events
- Dashboard for security metrics

---

### 11.2 Intrusion Detection

**Current**: Not implemented

**Recommended**:
- Failed authentication attempt tracking
- Unusual API usage patterns
- Webhook signature verification
- IP-based rate limiting

---

## 12. Security Best Practices

### 12.1 Development

**✅ DO**:
- Use environment variables for secrets
- Validate all user input
- Use parameterized queries
- Encrypt sensitive data
- Log security events
- Keep dependencies updated

**❌ DON'T**:
- Commit secrets to git
- Log sensitive data
- Use raw SQL queries
- Trust user input
- Expose internal errors to users

---

### 12.2 Deployment

**✅ DO**:
- Use HTTPS in production
- Set secure cookie flags
- Use strong encryption keys
- Enable database encryption
- Regular security audits
- Keep systems updated

**❌ DON'T**:
- Use development keys in production
- Expose internal APIs
- Skip security headers
- Use weak passwords
- Disable security features

---

## 13. Security Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                        User Browser                          │
│                    (HTTPS/TLS 1.2+)                         │
└──────────────────────────┬──────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    Frontend (Next.js)                        │
│  - JWT stored in localStorage                                │
│  - All API calls include JWT token                          │
└──────────────────────────┬──────────────────────────────────┘
                           │
                           │ HTTPS + JWT
                           ▼
┌─────────────────────────────────────────────────────────────┐
│              Backend API (FastAPI)                          │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Authentication Layer                                │  │
│  │  - JWT validation                                    │  │
│  │  - User context extraction                           │  │
│  └──────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Authorization Layer                                 │  │
│  │  - User ID filtering                                 │  │
│  │  - Permission checks                                 │  │
│  └──────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Encryption Layer                                     │  │
│  │  - Per-user key derivation                            │  │
│  │  - Token encryption/decryption                        │  │
│  └──────────────────────────────────────────────────────┘  │
└───────────┬───────────────────────────────┬────────────────┘
            │                               │
            │                               │
            ▼                               ▼
┌──────────────────────┐      ┌──────────────────────────────┐
│   PostgreSQL         │      │   Redis (Celery Queue)       │
│  - Encrypted data    │      │  - Task queue                │
│  - User isolation    │      │  - Isolated database         │
│  - Event logs        │      └──────────────────────────────┘
└──────────────────────┘
            │
            │ (TLS)
            ▼
┌─────────────────────────────────────────────────────────────┐
│                    Plaid API                                │
│              (TLS 1.2+, OAuth)                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 14. Security Checklist

### Pre-Deployment

- [ ] All secrets in environment variables (not in code)
- [ ] HTTPS enabled in production
- [ ] Database encryption enabled
- [ ] Strong encryption keys generated
- [x] Rate limiting on sign-in, sync and webhooks
- [ ] CORS properly configured
- [ ] Security headers set
- [ ] Error tracking configured
- [ ] Logging configured
- [ ] Backup encryption enabled

### Ongoing

- [ ] Regular dependency updates
- [ ] Security patch monitoring
- [ ] Log review
- [ ] Access audit
- [ ] Penetration testing (annual)
- [ ] Compliance audits

---

## 15. Incident Response

### Security Incident Procedure

1. **Detection**: Monitor logs, alerts, user reports
2. **Containment**: Isolate affected systems
3. **Investigation**: Analyze logs, identify scope
4. **Remediation**: Fix vulnerabilities, rotate keys
5. **Notification**: Notify affected users (if required)
6. **Documentation**: Document incident and response

### Reporting a vulnerability

Please report security issues privately to the maintainers instead of opening a public issue.

---

## 16. Developer Access & Encryption Exposure

### Question: Is per-user encryption exposed to application developers?

**Answer**: **Partially exposed, but keys are protected**

### What Developers Can See:

✅ **Implementation Code** (Visible):
- Encryption algorithm (Fernet)
- Key derivation method (PBKDF2)
- Encryption/decryption functions
- Code structure and logic

❌ **Actual Keys** (Protected):
- Master encryption key: Stored in `.env` (not in code)
- User-specific keys: Derived at runtime (never stored)
- Plaid access tokens: Encrypted in database (never in plaintext)

### Security Boundaries:

1. **Code Repository**:
   - Encryption implementation: ✅ Visible to developers
   - Master key: ❌ Not in repository (`.env` excluded)
   - Encrypted data: ✅ Visible (but useless without key)

2. **Runtime Environment**:
   - Master key: ✅ Loaded from `.env` (only on server)
   - User keys: ✅ Derived at runtime (in memory only)
   - Decrypted tokens: ✅ In memory during API calls (never logged)

3. **Developer Access Levels**:
   - **Code Access**: Can see HOW encryption works
   - **Key Access**: Only if they have server access + `.env` file
   - **Data Access**: Can see encrypted data, but can't decrypt without key

### Best Practices for Developer Access:

1. **Principle of Least Privilege**:
   - Developers don't need production `.env` access
   - Separate development/staging/production keys
   - Limit server access to operations team

2. **Key Management**:
   - Master key only on production servers
   - Key rotation process (requires re-encryption)
   - Key backup in secure location (password manager, vault)

3. **Audit Trail**:
   - Log all key access attempts
   - Monitor encryption/decryption operations
   - Alert on unusual patterns

### Summary:

- **Implementation**: Visible to developers (necessary for maintenance)
- **Keys**: Protected (`.env` file, not in code)
- **Data**: Encrypted (useless without keys)
- **Access Control**: Limit who can access production keys

**Recommendation**: Use separate keys for dev/staging/production, and restrict production key access to operations team only.

---

## Appendix A: Security Dependencies

### Python Packages:
- `cryptography`: Encryption (Fernet, PBKDF2)
- `python-jose`: JWT handling
- `pydantic`: Input validation
- `sqlalchemy`: ORM (SQL injection prevention)

### Frontend:
- React: XSS prevention (automatic escaping)

---

## Appendix B: Security Configuration

### Environment Variables:
```bash
# Security
ENCRYPTION_KEY=<32-byte Fernet key>
JWT_SECRET=<32-byte random string>

# Database
DATABASE_URL=postgresql://... (with TLS in production)

# Plaid
PLAID_CLIENT_ID=<from Plaid dashboard>
PLAID_SECRET=<from Plaid dashboard>
PLAID_ENV=production
```

---

## Encryption design notes

Plaid access tokens are encrypted with a key derived per user (section 2.1). An earlier version used one Fernet key for every user, which meant a single leaked key exposed every token and gave no isolation between users. Key derivation was chosen because it adds per-user isolation with no extra infrastructure and no stored per-user keys.

Two stronger options exist if you outgrow it:

| Approach | Isolation | Trade-off |
|---|---|---|
| Key derivation (current) | Per user | Free and simple. The master key is still a single secret: rotating it means re-encrypting every token. |
| Cloud KMS (AWS KMS, Azure Key Vault, Google Cloud KMS, HashiCorp Vault) | Per user | Managed rotation and audit logs, at the cost of a paid external dependency and more integration work. |
| Keys derived from the user's password | Zero knowledge | Even operators cannot decrypt, but a password reset loses the data and background syncs cannot run without the user present. |

---

## Keeping your own keys safe

All secrets live in `backend/.env`, which is gitignored. Only `backend/.env.example`, with placeholder values, is tracked.

| Data | Where it lives | Encrypted |
|---|---|---|
| Plaid API keys, `ENCRYPTION_KEY`, `JWT_SECRET` | `backend/.env` | No (protect the file) |
| Plaid access tokens | PostgreSQL | Yes, per user |
| Account numbers | PostgreSQL | No (stored masked, for example "1234") |
| Transactions, user emails | PostgreSQL | No |

Check your setup from the repository root:

```bash
# .env must not be tracked: this should print nothing
git ls-files | grep "\.env$"

# .env must be ignored: this should list backend/.env
git status --ignored | grep backend/.env

# Restrict the file to your own user
chmod 600 backend/.env

# The key must be a real generated value, not the placeholder
grep ENCRYPTION_KEY backend/.env
```

Good habits:

- Use different credentials for sandbox and production, and never use production Plaid keys in development.
- Do not paste `.env` contents into chat, email, screenshots or code.
- Keep an encrypted backup of your production `.env`. Losing `ENCRYPTION_KEY` means every user must re-link their accounts.
- In production, store secrets in your host's secret manager (for example AWS Secrets Manager, or the environment variable settings on Railway, Vercel or Heroku) and turn on database encryption at rest.

---

## If a credential is exposed

**Plaid keys**
1. Rotate them at https://dashboard.plaid.com/developers/keys.
2. Update `backend/.env` and restart the backend.

**Encryption key**
1. Generate a new one with `python3 scripts/generate_keys.py` (from `backend/`).
2. Tokens encrypted with the old key can no longer be decrypted, so users have to re-link their accounts once.

**JWT secret**
1. Generate a new one the same way. Every existing session is invalidated and users sign in again.

**Database**
1. Access tokens are encrypted, so they are not directly usable.
2. Rotate the encryption key and the JWT secret anyway, and review the `event_log` table.

A key that was ever committed stays in git history, so always rotate it rather than only deleting it.

---

## Further reading

- Plaid security: https://plaid.com/security/
- Fernet: https://cryptography.io/en/latest/fernet/
- JWT best practices: https://tools.ietf.org/html/rfc8725
- OWASP Top 10: https://owasp.org/www-project-top-ten/
