#!/bin/bash

# Start only Admin Frontend (for independent access)

set -e

echo "🔐 Starting BeeWise Admin Frontend..."
echo ""

cd admin-frontend

# Check if node_modules exists
if [ ! -d "node_modules" ]; then
    echo "Installing dependencies..."
    npm install
fi

echo "Starting admin frontend on http://localhost:3001"
npm run dev

