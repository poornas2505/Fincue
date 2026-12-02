# FinCue 🐝

Personal finance application with Plaid integration for tracking bank accounts and investments.

FinCue is an MVP personal finance platform that:
- Connects bank and brokerage accounts via Plaid
- Syncs transactions and investment holdings
- Provides cashflow insights, runway calculations, and spending analysis
- Prevents duplicate accounts with smart validation
- Exports data to CSV

## Screenshots

These use synthetic demo data from `backend/scripts/seed_demo_data.py`. Every name, account and amount is made up.

| Overview | Accounts |
|---|---|
| ![Overview with totals, the hourly finance note and cashflow](docs/screenshots/overview.png) | ![Linked bank, card, mortgage and brokerage accounts](docs/screenshots/accounts.png) |
| **Activity** | **Cashflow** |
| ![Transactions with in-store and online tags and locations](docs/screenshots/activity.png) | ![Money flow from income to spending categories](docs/screenshots/insights-cashflow.png) |
| **Trips** | **Subscriptions** |
| ![Tracked trips and detected travel expenses](docs/screenshots/insights-trips.png) | ![Detected recurring charges with next expected dates](docs/screenshots/insights-subscriptions.png) |
| **Investments** | **Properties** |
| ![Brokerage holdings with live prices and gain or loss](docs/screenshots/investments.png) | ![Home value, equity against the linked mortgage, and appreciation](docs/screenshots/properties.png) |

To see the app with the same data, run `python scripts/seed_demo_data.py` from `backend/` against a local database and sign in as `demo@example.com` with the password `fincue-demo-2026`.

## Not implemented yet

FinCue is an MVP. Before running it for anyone other than yourself, know what it does not do yet:

- Rate limiting covers only sign-in, sign-up, sync and the Plaid webhook. Other endpoints are not limited.
- Password sign-up does not verify the email address, and there is no password reset by email or two-factor sign-in.
- Sign-in tokens are kept in browser storage, not HttpOnly cookies.
- HTTPS is not on by default. A default start serves plain HTTP on this computer only.
- Only Plaid access tokens are encrypted in the database. Transactions, balances and emails are plain rows.
- There is no audit log, no automated data retention, and no independent security review.

The full list, and everything that is implemented, is in [docs/security.md](docs/security.md).

## Quick start

You need Python 3.11+, Node.js 20.9+, PostgreSQL 14+, Redis, and a free [Plaid](https://dashboard.plaid.com/signup) sandbox account.

```bash
# Backend
cd backend
pip install -r requirements.txt
createdb fincue
cp .env.example .env
python3 scripts/generate_keys.py     # paste the two keys, and your Plaid keys, into .env
alembic upgrade head
uvicorn app.main:app --reload

# Frontend (new terminal)
cd frontend
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

Open http://localhost:3000, click **Connect Account**, and sign in to the Plaid sandbox with `user_good` / `pass_good`.

Once everything is installed, `./start.sh` and `./stop.sh` start and stop all services, and `./dev.sh` runs them with auto-reload. `FINCUE_PROD=1 ./start.sh` runs optimized builds without the development servers.

The full walkthrough, including Docker, the Celery worker, the admin app and troubleshooting, is in **[docs/setup.md](docs/setup.md)**.

## Documentation

| Topic | Guide |
|---|---|
| Local setup and troubleshooting | [docs/setup.md](docs/setup.md) |
| Helper scripts | [docs/scripts.md](docs/scripts.md) |
| Manual test scenarios | [docs/testing.md](docs/testing.md) |
| Sign in with Google | [docs/google-oauth.md](docs/google-oauth.md) |
| OAuth bank connections (Plaid) | [docs/plaid-oauth.md](docs/plaid-oauth.md) |
| Invitation emails | [docs/email.md](docs/email.md), [docs/email-production.md](docs/email-production.md) |
| Transaction categorization | [docs/categorization.md](docs/categorization.md) |
| Architecture and database schema | [docs/architecture.md](docs/architecture.md) |
| Security | [docs/security.md](docs/security.md) |
| Deployment | [docs/deployment.md](docs/deployment.md) |
| Admin app | [admin-frontend/README.md](admin-frontend/README.md) |

## Project layout

```
fincue/
├── backend/          # FastAPI API, Celery workers, Alembic migrations
├── frontend/         # Next.js consumer app (port 3000)
├── admin-frontend/   # Next.js admin dashboard (port 3001)
├── app_setup/        # Small GUI that writes Google OAuth settings to backend/.env
├── docs/             # Guides
└── site/             # Static landing page
```

- **Backend**: FastAPI, PostgreSQL with SQLAlchemy, the official Plaid Python SDK, and Celery with Redis and Celery Beat for periodic sync
- **Frontends**: Next.js 16 (App Router), TypeScript, Tailwind CSS, react-plaid-link
- **API docs**: with the backend running, Swagger UI is at http://localhost:8000/docs and ReDoc at http://localhost:8000/redoc

## Features

### Core Features (Implemented)
- ✅ Link accounts via Plaid (all account types: depository, credit, loan, investment)
- ✅ Automatic transaction and investment syncing (every 2 hours via Celery Beat)
- ✅ Webhook-based real-time syncing
- ✅ Investment holdings & transactions sync
- ✅ Property management with Zillow integration and equity calculation
- ✅ Cashflow insights, runway calculations, spending analysis
- ✅ CSV exports (transactions, holdings, investment transactions)
- ✅ User tier system (Basic, Plus, Pro) with tier-based transaction history limits
- ✅ Admin dashboard for user and tier management
- ✅ Per-user encryption for enhanced security
- ✅ Account reconnection flow for expired tokens

### User Tiers
- **Basic**: Free tier with last 3 months of transaction history
- **Plus**: $9.99/month with last 3 months of transaction history + priority support
- **Pro**: $19.99/month with full transaction history + all features

Users cannot change their own tier. There is no payment integration yet, so a tier is set only from the admin dashboard (`PATCH /admin/users/{user_id}/tier`). Moving a user to Pro queues a full-history sync for their linked items.

### Future Enhancements
- Recurring transaction detection
- Alerts (low balance, large transactions)
- Advanced P/L calculations
- Multi-currency support
- Mobile apps

## Security

- **Sign-in**: email and password (scrypt hashes) or Google, with 30-minute access tokens and rotating refresh tokens that can be revoked
- **Per-user data**: every data endpoint requires a signed-in user, and queries are filtered by that user
- **Encrypted Plaid tokens**: encrypted with keys derived per user, and the master key can be rotated without re-linking banks
- **Verified webhooks**: Plaid webhooks are checked against Plaid's signature
- **Local by default**: the app, Postgres and Redis listen on this computer only unless you choose to share them
- **Secrets in the environment**: no keys ship with the code; `backend/.env` is gitignored

What is still missing is listed under [Not implemented yet](#not-implemented-yet). Details are in [docs/security.md](docs/security.md).

**Data sent to other services.** Bank data comes from Plaid. A property's address is sent to Zillow when you add a home. AI categorization is off by default: if you set `ENABLE_AI_CATEGORIZATION=true`, the merchant name, description and amount of transactions that no built-in rule matches are sent to OpenAI, and merchant text can contain people's names. Finance chat runs on a local model.

## Configuration and API keys

FinCue does not ship with any API keys. You bring your own: copy the example file and fill in your values. `backend/.env` is gitignored, so your keys stay on your machine.

```bash
cd backend
cp .env.example .env
python3 scripts/generate_keys.py   # prints ENCRYPTION_KEY and JWT_SECRET to paste into .env
```

| Variable | Required | Used for | Where to get it |
|---|---|---|---|
| `PLAID_CLIENT_ID`, `PLAID_SECRET` | Yes | Linking bank and investment accounts | [Plaid dashboard](https://dashboard.plaid.com/developers/keys) (sandbox is free) |
| `ENCRYPTION_KEY` | Yes | Encrypting stored Plaid tokens | `python3 scripts/generate_keys.py` |
| `JWT_SECRET` | Yes | Signing login tokens | `python3 scripts/generate_keys.py` |
| `OPENAI_API_KEY`, `ENABLE_AI_CATEGORIZATION=true` | No | AI transaction categorization (off by default) | [OpenAI API keys](https://platform.openai.com/api-keys) |
| `POLYGON_API_KEY` | No | Live stock prices | [Polygon.io](https://polygon.io/dashboard/api-keys), or `./add_polygon_key.sh YOUR_KEY` |
| `ALPHA_VANTAGE_API_KEY` | No | Live stock prices | [Alpha Vantage](https://www.alphavantage.co/support/#api-key) |
| `FINNHUB_API_KEY` | No | Live stock prices | [Finnhub](https://finnhub.io/dashboard) |
| `ZILLOW_API_KEY` | No | Property values | [Zillow on RapidAPI](https://rapidapi.com/zillow-com1/api/zillow), or `./add_zillow_key.sh YOUR_KEY` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | No | Sign in with Google | [Google Cloud console](https://console.cloud.google.com/apis/credentials), see [docs/google-oauth.md](docs/google-oauth.md) |
| `SMTP_*` | No | Collaborator invitation emails | Your email provider, see [docs/email.md](docs/email.md) |
| `ADMIN_EMAILS` | No | Who can open the admin app. Empty means nobody | Your own email addresses, comma-separated |
| `ALLOWED_ORIGINS` | No | Extra browser addresses allowed to call the API. Localhost and `FRONTEND_URL` are always allowed | The address you open the app from, for example `http://192.168.1.20:3000` |

See `backend/.env.example` for the full list, including database and Redis URLs. Never commit a real key. If one is ever committed, rotate it, because it stays in git history.

**Frontend** (`.env.local`):
```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
```

## License

FinCue is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE). You can use, modify, and share it for free for any noncommercial purpose, such as personal use, research, or evaluation.

Commercial use is not covered by that license and requires a separate paid license. To get one, email fincueai@gmail.com.

## Support

For issues or questions, contact: fincueai@gmail.com
