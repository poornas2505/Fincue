#!/bin/bash

# BeeWise Development Script
# Opens services in separate terminal tabs (macOS only)

set -e

if [ "$(uname -s)" != "Darwin" ]; then
    echo "dev.sh opens macOS Terminal tabs and is unchanged for Mac users."
    echo "On Linux, run ./start.sh instead. It uses Docker or local Postgres and Redis."
    exit 1
fi

echo "🐝 Starting BeeWise in development mode..."

# Create logs directory
mkdir -p logs

# Function to run command in new Terminal tab
run_in_tab() {
    osascript <<EOF
tell application "Terminal"
    activate
    tell application "System Events" to keystroke "t" using {command down}
    do script "cd \"$(pwd)\" && $1" in front window
end tell
EOF
}

# Check services
echo "Checking PostgreSQL and Redis..."
brew services list | grep -q "postgresql@14.*started" || brew services start postgresql@14
brew services list | grep -q "redis.*started" || brew services start redis

echo ""
echo "Opening services in separate tabs..."

# Start backend in new tab
run_in_tab "echo '🔧 Backend API' && cd backend && source venv/bin/activate && uvicorn app.main:app --reload"

sleep 2

# Start worker in new tab
run_in_tab "echo '⚙️  Celery Worker' && cd backend && source venv/bin/activate && celery -A app.worker worker --loglevel=info"

sleep 2

# Start beat in new tab
run_in_tab "echo '⏰ Celery Beat' && cd backend && source venv/bin/activate && celery -A app.worker beat --loglevel=info"

sleep 2

# Start frontend in new tab
run_in_tab "echo '⚛️  Consumer Frontend' && cd frontend && npm run dev"

sleep 2

# Start admin frontend in new tab (optional)
if [ -d "admin-frontend/node_modules" ]; then
    run_in_tab "echo '🔐 Admin Frontend' && cd admin-frontend && npm run dev"
fi

echo ""
echo "✅ Services starting in separate Terminal tabs!"
echo ""
echo "📊 URLs:"
echo "  Consumer Frontend: http://localhost:3000"
echo "  Admin Frontend:    http://localhost:3001"
echo "  Backend:           http://localhost:8000"
echo "  API Docs:          http://localhost:8000/docs"
echo ""

