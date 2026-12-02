# FinCue Development Scripts

Quick scripts to manage your FinCue development environment.

## 🚀 Quick Start Scripts

### Option 1: Background Mode (Recommended for Quick Testing)
```bash
./start.sh    # Start all services in background
./status.sh   # Check what's running
./stop.sh     # Stop all services
```

**Pros:** Fast, single command, services run in background  
**Cons:** Logs go to files, not visible in terminal  
**Use when:** Quick testing, running in background

### Option 2: Development Mode (Recommended for Active Development)
```bash
./dev.sh      # Opens each service in a new Terminal tab
```

**Pros:** Each service in its own tab, see logs directly, easy to restart individual services  
**Cons:** Opens multiple tabs  
**Use when:** Active development, need to see real-time logs

---

## 📋 Script Details

### `./start.sh` - Start All Services in Background
Starts backend, worker, and frontend as background processes.

**What it does:**
- ✅ Checks PostgreSQL and Redis are running
- ✅ Starts Backend API (port 8000)
- ✅ Starts Celery Worker
- ✅ Starts Frontend (port 3000)
- ✅ Logs to `logs/` directory

**Who can reach it:** only this computer. The backend and both frontends listen
on `127.0.0.1`. To open the app from another device, start it with
`FINCUE_HTTPS=1 ./start.sh`, which shares one HTTPS address and keeps the plain
HTTP ports local. `FINCUE_HOST=0.0.0.0` puts the plain HTTP ports on the network
and should only be used on a network you fully trust. In that mode the script
also tells the API and both apps this computer's network address, so pages opened
from another device are allowed to call the API.

**Production mode:** `FINCUE_PROD=1 ./start.sh` runs the API without auto-reload
and both frontends as optimized builds (`next build`, then `next start`) instead
of the development servers. The first start takes longer because of the build.
Build output goes to `logs/frontend-build.log` and `logs/admin-frontend-build.log`.
Use this mode whenever anyone other than you can reach the app.

**After running:**
```bash
# View logs
tail -f logs/backend.log
tail -f logs/worker.log
tail -f logs/frontend.log

# Check status
./status.sh

# Stop everything
./stop.sh
```

---

### `./stop.sh` - Stop All Services
Gracefully stops all running FinCue services.

**What it does:**
- Stops Frontend
- Stops Celery Worker
- Stops Backend API
- Cleans up processes on ports 3000 and 8000
- Removes PID files

---

### `./dev.sh` - Development Mode (macOS Terminal Tabs)
Opens each service in its own Terminal tab for development.

**What it does:**
- Opens Backend API in new tab
- Opens Celery Worker in new tab
- Opens Frontend in new tab

**Perfect for:**
- Active development
- Seeing real-time logs
- Restarting individual services
- Debugging

**To stop:** Just close the tabs or press `Ctrl+C` in each tab

---

### `./status.sh` - Check Service Status
Shows the status of all services.

**Sample output:**
```
🐝 FinCue Status
==================

System Services:
✓ PostgreSQL
✓ Redis

FinCue Services:
✓ Backend API (PID: 12345, Port: 8000)
✓ Celery Worker (PID: 12346, Port: )
✓ Frontend (PID: 12347, Port: 3000)

URLs:
✓ Backend:  http://localhost:8000
✓ API Docs: http://localhost:8000/docs
✓ Frontend: http://localhost:3000
```

---

## 🔧 Common Workflows

### Daily Development
```bash
# Morning: Start everything
./dev.sh

# Work on code...
# Each service is in its own tab
# Make changes, services auto-reload

# End of day: Close tabs or Ctrl+C
```

### Quick Test
```bash
# Start everything
./start.sh

# Test the app
open http://localhost:3000

# Check logs if needed
tail -f logs/backend.log

# All done
./stop.sh
```

### Troubleshooting
```bash
# Check what's running
./status.sh

# If something is stuck
./stop.sh  # Force stop everything

# Restart fresh
./start.sh
```

---

## 🎭 Demo data

`backend/scripts/seed_demo_data.py` fills a local database with one synthetic household: a year of checking, savings and card activity, a mortgage, two brokerage accounts with holdings, a home, two confirmed trips (and one the app will suggest), and a finance note for the Overview page. Nothing is fetched from Plaid, and every name, account and amount is invented. Dates are relative to today, so the data always looks current.

```bash
cd backend
python scripts/seed_demo_data.py           # create demo@example.com
python scripts/seed_demo_data.py --reset   # delete and recreate it
```

Sign in with `demo@example.com` and `fincue-demo-2026`. `--email` and `--password` change those. If the database has no tables yet, the script creates them from the models. Use it on a development database only. It was used to make the screenshots in [docs/screenshots](screenshots).

## 📝 Log Files

When using `./start.sh`, logs are written to:
- `logs/backend.log` - Backend API logs
- `logs/worker.log` - Celery worker logs
- `logs/frontend.log` - Frontend dev server logs

**View logs:**
```bash
# Follow backend logs
tail -f logs/backend.log

# Search logs
grep "error" logs/backend.log

# View all recent logs
tail -n 50 logs/*.log
```

---

## 🛠️ Manual Commands

If you prefer to run services manually:

### Backend:
```bash
cd backend
source venv/bin/activate
uvicorn app.main:app --reload
```

### Worker:
```bash
cd backend
source venv/bin/activate
celery -A app.worker worker --loglevel=info
```

### Frontend:
```bash
cd frontend
npm run dev
```

---

## 💡 Tips

1. **Use `./dev.sh` for active development** - You can see all logs and restart services independently
2. **Use `./start.sh` for background** - When you need services running but don't need to see logs
3. **Run `./status.sh` anytime** - Quick check of what's running
4. **`./stop.sh` is your friend** - Clean slate restart if anything gets stuck

---

## 🐛 Troubleshooting

### Port already in use
```bash
./stop.sh  # Will clean up ports
```

### Services won't start
```bash
# Check system services
brew services list

# Start if needed
brew services start postgresql@14
brew services start redis
```

### Logs not showing
```bash
# Make sure logs directory exists
mkdir -p logs

# Check permissions
ls -la logs/
```

### Can't stop services
```bash
# Force kill everything
./stop.sh

# If that doesn't work, manual cleanup:
lsof -ti:8000 | xargs kill -9  # Backend
lsof -ti:3000 | xargs kill -9  # Frontend
pkill -f "celery"              # Worker
```

---

## 📚 Related Files

- [setup.md](setup.md) - Setup guide
- [README](../README.md) - Project overview

Enjoy coding! 🐝✨

