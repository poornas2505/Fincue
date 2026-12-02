# Security

What BeeWise does to protect financial data, where each protection lives in the code, and what it does not do yet. Every statement here describes code in this repository. If you change the code, change this page in the same pull request.

## Not implemented yet

Read this list before you run BeeWise for anyone other than yourself.

- **Rate limiting covers the routes in the table below, not every endpoint.** Sign-in, password change, sync, the Plaid webhook and the routes that call a paid or slow service are limited. Ordinary read and write routes are not.
- **Sign-up links are written to the backend log when SMTP is not set.** Anyone who can read that log can see them. A link still does nothing without the sign-up password.
- **Password accounts created before sign-up required a confirmed email are not re-checked.** They keep signing in. Their password is removed the first time Google sign-in links to them. An account that was already linked to Google before this change keeps whatever password it had.
- **No password reset by email, and no two-factor sign-in.** A signed-in user can change their password in Settings. Someone who has forgotten theirs needs an operator to run `backend/scripts/set_password.py`.
- **Sessions are held in browser storage, not HttpOnly cookies.** Script running in the page could read the tokens. The content security policy reduces that risk but does not remove it.
- **HTTPS is not on by default.** A default start serves plain HTTP on this computer only. Sharing on a network should use `BEEWISE_HTTPS=1`.
- **Only Plaid access tokens are encrypted in the database.** Transactions, balances, emails and names are stored as plain rows. Turn on disk or database encryption on the host.
- **The merchant category cache is shared by all users.** See [Shared data](#shared-data).
- **No audit log of sign-ins or admin actions,** no intrusion detection, and no automated data retention or account deletion flow.
- **No independent security review or penetration test** has been done on a running deployment.

## Sign-in and sessions

Code: `backend/app/routers/auth.py`, `backend/app/security.py`, `backend/app/services/sessions.py`, `backend/app/services/google_oauth.py`.

There are two ways to sign in.

**Email and password.** `POST /auth/register` and `POST /auth/login`. Passwords are 8 to 128 characters and are stored only as a salted scrypt hash (N=2^17, r=8, p=1, about 128 MB and a third of a second per check). The cost is stored with each hash, so hashes made with an older cost keep working and are replaced at the owner's next sign-in. A wrong password, an unknown address and a deactivated account all return the same 401. Signing in never creates an account.

`POST /auth/password` changes the password. It needs the current password, signs out every other device, and returns new tokens for the caller. An account that only signs in with Google has no password and cannot add one there, so a stolen access token is not enough to add a second way in.

**Sign-up needs a confirmed email.** `POST /auth/register` signs nobody in and creates no account. It stores a pending sign-up and emails a single-use link that is valid for 24 hours (only a hash of the link token is stored). `POST /auth/verify-email` takes the token from the link together with the sign-up password, creates the account and signs it in. Because the password is required, the owner of an address cannot activate a stranger's sign-up by clicking the link, and a stranger's sign-up cannot block the owner's own. `POST /auth/verify-email/resend` sends a fresh link. Until the link is confirmed, sign-in answers 403 to the right password and the usual 401 to anything else. Sign-up answers the same way whether or not the address already has an account; the owner of an existing account gets an email saying so instead of a link. Without SMTP settings the link is written to the backend log.

**One account per address.** Addresses are lowercased when they are received and looked up without regard to capitals, and the database has a unique index on `lower(email)`. `Boss@Example.com` and `boss@example.com` are the same account, so a look-alike cannot pick up the admin rights of an address in `ADMIN_EMAILS`.

**Google.** `GET /auth/google` starts the flow with a random `state` and a PKCE verifier, both kept in a short-lived HttpOnly cookie. The callback rejects a `state` that does not match that cookie, and rejects a Google account whose `email_verified` is not true. Returning users are matched on their Google account ID first. Google sign-in never inherits an unproven password: pending sign-ups for the address are discarded, and when Google links to a password account whose email was never confirmed, that password is removed and its sessions end (`python3 scripts/set_password.py` sets a new one). No token is put in the URL: the browser gets a single-use code that lasts 60 seconds, and the frontend swaps it for tokens with `POST /auth/google/exchange`.

**Tokens.**

| Token | Lifetime | Notes |
|---|---|---|
| Access token | 30 minutes (`ACCESS_TOKEN_MINUTES`) | JWT signed with HS256. The algorithm is fixed in code. Carries the user ID, a token version, issuer and audience. |
| Refresh token | 7 days from sign-in (`REFRESH_TOKEN_DAYS`) | Random value. Only its SHA-256 hash is stored. Replaced on every use, and refreshing does not extend the 7 days. |

- If a refresh token that was already replaced is used again, the whole session is ended, because that is what a stolen token looks like.
- `POST /auth/logout` ends the session on the server. Signing out also raises the user's token version, which rejects access tokens issued before it. A deactivated user is rejected on the next request.
- The API refuses to start if `JWT_SECRET` is shorter than 32 bytes.
- Both apps keep the tokens in `sessionStorage`, so they are dropped when the tab or browser closes.

## Who can see what

- Every data endpoint requires a signed-in user through `get_current_user`. Queries filter by the caller's user ID, including trip linking and the mortgage account on a property.
- The endpoints that are open by design are `/`, `/health`, the sign-in routes, `/auth/google/status`, `POST /webhooks/plaid` (which checks Plaid's signature instead) and the API documentation at `/docs` and `/redoc`.
- **Admin.** A user is an admin only when their email is listed in `ADMIN_EMAILS`. An empty list means nobody is an admin, and there is no built-in admin address. Admin routes cover the user list, tier changes, and the worker control and all-users status endpoints under `/investments`.
- **Tiers.** Users cannot change their own tier. Only an admin can, through `PATCH /admin/users/{user_id}/tier`.
- **Collaborators.** Only the owner can change or remove a collaboration. An invitation can be accepted only by the signed-in user whose email it was sent to. The link token lasts one day and the 6-digit code five minutes. The database stores only a keyed hash (HMAC-SHA256) of each, so reading the table does not let someone accept an invitation.

## Encryption of Plaid tokens

Code: `backend/app/security.py`.

- Each Plaid access token is encrypted with Fernet (AES-128-CBC with HMAC-SHA256) before it is stored, and is never returned by any endpoint.
- The Fernet key is derived per user from `ENCRYPTION_KEY` and the user ID with PBKDF2-SHA256, 100,000 iterations. This keeps one user's ciphertext from decrypting under another user's ID. It does not protect against a leaked `ENCRYPTION_KEY`: anyone with that key and the database can derive every user's key.

### Rotating the encryption key

The key can be changed without anyone re-linking a bank.

1. Generate a new key: `python3 scripts/generate_keys.py` (from `backend/`).
2. In `backend/.env`, put the new value in `ENCRYPTION_KEY` and move the old one to `ENCRYPTION_KEY_PREVIOUS`. Several old keys can be listed, comma-separated.
3. Restart the backend and the worker. Old rows are still readable, and new rows use the new key.
4. Run `python3 scripts/rotate_encryption_key.py` to preview, then again with `--execute` to re-encrypt.
5. When it reports nothing left on an old key, remove `ENCRYPTION_KEY_PREVIOUS` and restart.

Invitations sent before the rotation keep working while the old key is listed.

## Plaid webhooks

Code: `backend/app/routers/webhooks.py`, `backend/app/services/plaid_webhook_verification.py`.

`POST /webhooks/plaid` accepts a request only when its `Plaid-Verification` header holds a valid ES256 signature from a key fetched from Plaid, the token is less than five minutes old, and the signed SHA-256 matches the request body. The endpoint is rate limited and ignores repeats of the same webhook within 10 seconds. A webhook only triggers a sync that pulls from Plaid, so it cannot insert data by itself.

## Rate limiting

Code: `backend/app/rate_limit.py`.

| Routes | Limit |
|---|---|
| `POST /auth/login`, `POST /auth/register` | 5 per minute per client address, shared between the two |
| `POST /auth/login` | Also 10 per 15 minutes per email address, from any client address |
| `POST /auth/password` | 5 per 15 minutes per user |
| `POST /me/finance-chat`, `POST /me/finance-health` | 20 per minute per user, shared between the two |
| `POST /properties/`, `POST /properties/{id}/refresh` | 20 per minute per user, shared between the two |
| `POST /properties/refresh-all` | 5 per minute per user |
| `POST /collaborators` (send an invitation) | 10 per hour per user |
| `GET /auth/location/zipcode/{zipcode}` | 20 per minute per user |
| `POST /auth/verify-email`, `POST /auth/verify-email/resend` | 5 per minute per client address, shared between the two |
| Sync routes | 10 per minute per user |
| `POST /webhooks/plaid` | 120 per minute per client address |

Counts are kept in Redis. If Redis is unreachable, each API process counts by itself, so the limits stay on. `RATE_LIMIT_ENABLED=false` turns them off. `backfill_days` on a sync request is capped at 730.

The per-email sign-in limit counts every attempt, right or wrong, so someone who keeps guessing at an address can keep its owner out of password sign-in for up to 15 minutes at a time. Google sign-in is not affected.

The client address is the one the connection came from. `scripts/lan-https-proxy.js` passes the real address of each computer on the network in `X-Forwarded-For` and overwrites any value the caller sent, and uvicorn accepts that header only from this machine. If you put another reverse proxy in front of the API, it must overwrite the header too.

## Network exposure

Code: `start.sh`, `docker-compose.yml`, `scripts/lan-https-proxy.js`, `backend/app/main.py`.

- **Default start.** `./start.sh` binds the API and both frontends to `127.0.0.1`. Nothing is reachable from another device.
- **Sharing over HTTPS.** `BEEWISE_HTTPS=1` keeps the plain HTTP ports local and serves one HTTPS address for other devices.
- **Sharing over plain HTTP.** `BEEWISE_HOST=0.0.0.0` still works and prints a warning. Tokens and bank data then cross the network unencrypted, so use it only on a network you fully trust.
- **Postgres and Redis in Docker** are published on `127.0.0.1` only. Postgres and Redis both require a password, generated into the gitignored `.env` next to `docker-compose.yml`.
- **CORS.** The API answers browsers only from an exact list of origins: `localhost` and `127.0.0.1` on ports 3000 and 3001, `FRONTEND_URL`, and anything in `ALLOWED_ORIGINS`. There is no wildcard and no "any private address" rule. With `BEEWISE_HOST`, `start.sh` adds this computer's own network address for that run. Allowed methods are GET, POST, PUT, PATCH, DELETE and OPTIONS, and allowed request headers are `Authorization` and `Content-Type`.
- **Setup tool.** `app_setup` writes `backend/.env`, so it listens on `127.0.0.1` only, checks that the `Host` and `Origin` headers are local, and rejects values that contain line breaks.

### Production mode

`BEEWISE_PROD=1 ./start.sh` runs the API without auto-reload and both frontends as optimized builds (`next build`, then `next start`) instead of the development servers. Use it whenever anyone other than you can reach the app. Keep `DEBUG=false`, which is the default: `DEBUG=true` adds stack traces to error responses.

## Browser protections

Code: `frontend/next.config.js`, `admin-frontend/next.config.js`.

Both apps send these headers on every page.

| Header | Value |
|---|---|
| `Content-Security-Policy` | Scripts, styles, images and connections limited to the app itself, the API and, in the main app, Plaid Link. `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`. |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `no-referrer` |
| `X-Frame-Options` | `DENY` |
| `Permissions-Policy` | Camera, microphone and location off |

The policy allows inline scripts and styles, which Next.js needs, so it is not a complete defence against script injection. `eval` is allowed only by the development server. Neither app uses `dangerouslySetInnerHTML`, `innerHTML` or `eval`, and React escapes bank-supplied text such as merchant names.

## Input and output handling

- **SQL.** All queries go through the SQLAlchemy ORM with bound parameters. Request bodies are validated by Pydantic schemas.
- **Invitation email.** Every value placed in the HTML body, including the sender's name, is escaped. Names are limited to 80 characters.
- **CSV exports.** A text cell that starts with `=`, `+`, `-`, `@`, tab or carriage return is prefixed with a single quote, so a spreadsheet shows it as text and does not run it as a formula. Amounts stay numeric.
- **Error messages.** When a call to Plaid, Zillow, Google or the database fails unexpectedly, the client gets a fixed message and a short reference. The full error is written to the server log next to the same reference (`backend/app/errors.py`).

## Shared data

Most tables are per user. Two things are shared or leave the machine.

- **Merchant category cache.** `merchant_categories` maps a lower-cased merchant string to a category from a fixed list, for all users. It is written only when AI categorization is on. A merchant string can contain a person's name (for example a Zelle descriptor), and the category chosen for the first user is reused for the next. No endpoint lists the table.
- **OpenAI.** `ENABLE_AI_CATEGORIZATION` is off by default. When you turn it on, the merchant name, description and amount of a transaction that no built-in rule matches are sent to OpenAI. See [categorization.md](categorization.md).
- **Zillow.** A property's address is sent to the Zillow API to look up its value. A Zillow ID is unique per user, so two users can track the same home without either seeing an error about the other.
- **Finance chat and health notes** run on a local model through Ollama and are not sent to an outside service.

## Background jobs

The Celery worker accepts JSON messages only, so a reachable broker does not give code execution through pickled tasks. Tasks carry IDs, not tokens: a task loads the item and decrypts its Plaid token only when it runs.

## Dependencies and CI

Code: `.github/workflows/ci.yml`.

Every pull request runs the backend tests, type-checks and builds both frontends, audits Python and npm dependencies (`pip-audit`, `npm audit`), and scans for committed secrets (gitleaks). The backend tests in `backend/tests` cover sign-in and sessions, two-user checks for trip linking, webhook verification, rate limits, CSV escaping, error messages, key rotation, invitation hashing and the CORS list.

## Keeping your own keys safe

All secrets live in `backend/.env`, which is gitignored. Only `backend/.env.example`, with placeholder values, is tracked.

| Data | Where it lives | Encrypted |
|---|---|---|
| Plaid API keys, `ENCRYPTION_KEY`, `JWT_SECRET` | `backend/.env` | No (protect the file) |
| Plaid access tokens | PostgreSQL | Yes, per user |
| Passwords | PostgreSQL | Stored as scrypt hashes only |
| Refresh tokens, invitation tokens and codes | PostgreSQL | Stored as hashes only |
| Account numbers | PostgreSQL | No (stored masked, for example "1234") |
| Transactions, balances, user emails | PostgreSQL | No |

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
- In production, store secrets in your host's secret manager and turn on database encryption at rest.

## If a credential is exposed

**Plaid keys**
1. Rotate them at https://dashboard.plaid.com/developers/keys.
2. Update `backend/.env` and restart the backend.

**Encryption key**
1. Follow [Rotating the encryption key](#rotating-the-encryption-key). Nobody has to re-link.
2. If the database may have been exposed together with the key, treat every Plaid access token as exposed: remove the affected bank connections so Plaid invalidates the tokens, and have users link again.

**JWT secret**
1. Generate a new one with `python3 scripts/generate_keys.py`. Existing access tokens stop working. Refresh tokens are not signed with this secret, so sessions continue after one refresh. To end every session as well, delete the rows in `refresh_tokens`.

**Database**
1. Plaid tokens are encrypted, and passwords, refresh tokens and invitation secrets are stored as hashes, so none of them is directly usable.
2. Rotate the encryption key and the JWT secret anyway, delete the rows in `refresh_tokens`, and review the `event_log` table.

A key that was ever committed stays in git history, so always rotate it. Deleting the file is not enough.

## Reporting a vulnerability

Please report security issues privately to the maintainers instead of opening a public issue.

## Further reading

- Plaid security: https://plaid.com/security/
- Plaid webhook verification: https://plaid.com/docs/api/webhooks/webhook-verification/
- Fernet: https://cryptography.io/en/latest/fernet/
- JWT best practices: https://tools.ietf.org/html/rfc8725
- OWASP Top 10: https://owasp.org/www-project-top-ten/
