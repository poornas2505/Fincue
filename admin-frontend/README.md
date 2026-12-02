# BeeWise Admin Frontend

BeeWise has two separate web apps that share one backend API (`backend/`):

| App | Folder | Port | For |
|---|---|---|---|
| Consumer app | `frontend/` | 3000 | End users managing their own finances |
| Admin app | `admin-frontend/` | 3001 | Whoever runs the BeeWise instance: users, tiers and platform statistics |

## Setup

```bash
cd admin-frontend
npm install
npm run dev
```

The admin app runs on http://localhost:3001. It talks to the backend on `localhost:8000`, so no extra configuration is needed locally.

From the repository root you can also run:

```bash
./start-admin.sh   # admin app only
./start.sh         # backend, consumer app and admin app together
```

## Access

Admin access is controlled by the backend. Set `ADMIN_EMAILS` (comma-separated) in `backend/.env`; only those accounts can sign in to the admin app or call the `/admin/*` endpoints.

```bash
ADMIN_EMAILS=you@example.com,teammate@example.com
```

## Features

**Admin dashboard**
- View all users with statistics
- Filter by tier (Basic, Plus, Pro)
- Search users by email or name
- Change a user's tier
- Platform statistics (users, items, accounts, transactions)

**Tier management**
- Basic and Plus: last 3 months of transaction history
- Pro: full transaction history since account creation
- Older transactions are cleaned up automatically when a user is downgraded from Pro
