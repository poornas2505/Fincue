# Setup guide

How to run BeeWise on your own machine (macOS, Linux or Windows). The short version is in the main [README](../README.md); this page has every step, plus troubleshooting.

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| Python | 3.11+ | [python.org](https://www.python.org/), or `brew install python@3.11` |
| Node.js | 18+ | [nodejs.org](https://nodejs.org/), or `brew install node` |
| PostgreSQL | 14+ | [postgresql.org](https://www.postgresql.org/), or `brew install postgresql@14` |
| Redis | any recent | [redis.io](https://redis.io/), or `brew install redis` |

You also need a free [Plaid](https://dashboard.plaid.com/signup) account for sandbox credentials.

Check what you have:

```bash
python3 --version
node --version
psql --version
redis-cli --version
```

## 1. Start PostgreSQL and Redis

Pick one option.

**Docker** (starts both, using `docker-compose.yml`):

```bash
make docker-up      # make docker-down stops them
```

Both are published on `127.0.0.1` only, so other devices on your network cannot
reach them, and both need a password. `make docker-up` (and `./start.sh`) creates
a gitignored `.env` file in the repo root with `POSTGRES_PASSWORD` and
`REDIS_PASSWORD`, then prints the `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`
and `CELERY_RESULT_BACKEND` lines to copy into `backend/.env`. `./start.sh` adds
the Redis password for you, so with it only `DATABASE_URL` needs setting.

If you already ran the Docker database before this change, its password is still
the one it was created with. The scripts reuse the password from the
`DATABASE_URL` in `backend/.env`, so nothing needs to change. To switch to a new
one, run `ALTER USER beewise PASSWORD '...'` in `psql` and update both files.

**Installed locally** (macOS with Homebrew shown):

```bash
brew services start postgresql@14
brew services start redis
createdb beewise
```

## 2. Backend

```bash
cd backend

# Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Create your config file and generate the two security keys
cp .env.example .env
python3 scripts/generate_keys.py  # prints ENCRYPTION_KEY and JWT_SECRET
```

Edit `backend/.env` and fill in at least:

- `PLAID_CLIENT_ID` and `PLAID_SECRET` (see [Plaid credentials](#plaid-credentials))
- `ENCRYPTION_KEY` and `JWT_SECRET` (from `generate_keys.py`)
- `DATABASE_URL`, if yours differs from the default

The full list of variables, including the optional ones, is in the README's [Configuration and API keys](../README.md#configuration-and-api-keys) section and in `backend/.env.example`.

Then create the tables and start the API:

```bash
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Leave this running.

### Background worker (optional)

Automatic transaction syncing and scheduled jobs run on Celery, which needs Redis. In a second terminal:

```bash
cd backend
source venv/bin/activate
celery -A app.worker worker --loglevel=info
```

For the periodic sync schedule, run Celery Beat in a third terminal:

```bash
celery -A app.worker beat --loglevel=info
```

## 3. Frontend

In a new terminal:

```bash
cd frontend
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

On Windows PowerShell, create the env file with:

```powershell
"NEXT_PUBLIC_API_URL=http://localhost:8000" | Out-File -FilePath .env.local
```

Open http://localhost:3000.

The admin dashboard is a separate app on port 3001. See [admin-frontend/README.md](../admin-frontend/README.md).

## 4. Try it

1. Open http://localhost:3000 and click **Connect Account**.
2. In Plaid Link, search for the institution **Platypus** and use the sandbox login:
   - Username: `user_good`
   - Password: `pass_good`
   - MFA code, if asked: `1234`
3. On the Accounts page, click **Sync Transactions**.
4. Look at your data in Overview, Activity and Investments.

More scenarios are in the [testing guide](testing.md).

## Verify everything works

- Backend health: http://localhost:8000/health returns `{"status":"healthy"}`
- API docs: http://localhost:8000/docs (Swagger UI) and http://localhost:8000/redoc
- Frontend: http://localhost:3000 shows the BeeWise home page
- Database: `psql beewise -c "\dt"` lists the tables

## Plaid credentials

1. Sign up at https://dashboard.plaid.com/signup.
2. Go to **Team Settings > Keys**.
3. Copy the **Client ID** and the **Sandbox secret**.
4. Paste them into `backend/.env` as `PLAID_CLIENT_ID` and `PLAID_SECRET`, and keep `PLAID_ENV=sandbox`.

Some banks require OAuth when you move beyond the sandbox. See [Plaid OAuth](plaid-oauth.md).

## Optional features

| Feature | Guide |
|---|---|
| Sign in with Google | [google-oauth.md](google-oauth.md), or the guided [App Setup tool](../app_setup/README.md) |
| Invitation emails | [email.md](email.md) |
| AI transaction categorization | [categorization.md](categorization.md) |

## Shortcuts

The Makefile wraps the common commands:

```bash
make help          # Show all commands
make keys          # Generate security keys
make backend       # Start backend (venv must be active)
make frontend      # Start frontend
make migrate       # Run DB migrations
make docker-up     # Start Postgres + Redis
make docker-down   # Stop Docker services
```

The `start.sh`, `stop.sh`, `dev.sh`, `status.sh` and `start-admin.sh` scripts start and stop everything at once. They are described in [scripts.md](scripts.md).

## Quick reference

| Service | Port |
|---|---|
| Frontend | 3000 |
| Admin frontend | 3001 |
| Backend | 8000 |
| PostgreSQL | 5432 |
| Redis | 6379 |

| What | Where |
|---|---|
| Backend config | `backend/.env` |
| Frontend config | `frontend/.env.local` |
| Backend logs | the terminal running `uvicorn` |
| Worker logs | the terminal running `celery` |
| Frontend logs | the browser console and the terminal running `npm run dev` |

## Database migrations

```bash
cd backend
alembic revision --autogenerate -m "description"   # after changing models.py
alembic upgrade head                               # apply
alembic downgrade -1                               # roll back one step
```

## Troubleshooting

**"Connection refused"**
- Check PostgreSQL and Redis are running: `brew services list`, or `docker ps` if you used Docker.
- Check that ports 8000 and 3000 are free.

**"alembic: command not found"**
- Activate the virtual environment: `source backend/venv/bin/activate`. You can also run `python -m alembic upgrade head`.

**"Module not found" (Python)**
- `pip install --upgrade -r backend/requirements.txt`, with the virtual environment active.

**"Module not found" (Node)**
- `cd frontend && npm install`

**"Invalid token" or other Plaid errors**
- Check `PLAID_CLIENT_ID` and `PLAID_SECRET` in `backend/.env`.
- Check `PLAID_ENV=sandbox` and that you copied the sandbox secret.
- Look at the API logs in the Plaid dashboard.

**Database migration errors**

On a fresh local database with nothing worth keeping, you can rebuild the schema. This deletes all data in it.

```bash
cd backend
alembic downgrade base
alembic upgrade head
```

**Still stuck?** Check the backend terminal and the browser console for the actual error, then confirm the values in `backend/.env`.
