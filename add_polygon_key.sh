#!/bin/bash
# Add your Polygon.io API key to the .env file (not committed to git)

if [ -z "$1" ]; then
    echo "Usage: ./add_polygon_key.sh YOUR_POLYGON_API_KEY"
    echo ""
    echo "📝 To get a Polygon.io API key:"
    echo "1. Visit: https://polygon.io/dashboard/api-keys"
    echo "2. Sign up for a free account"
    echo "3. Copy your API key and run this script with it"
    exit 1
fi

# Check if .env file exists, create if not
if [ ! -f .env ]; then
    touch .env
fi

# Remove existing POLYGON_API_KEY if it exists (portable across macOS and Linux)
grep -v '^POLYGON_API_KEY=' .env > .env.tmp
mv .env.tmp .env

# Add the new API key
echo "POLYGON_API_KEY=$1" >> .env

echo "✅ Polygon.io API key added to .env file"
echo "🔒 API key is in .gitignore and won't be committed to git"
