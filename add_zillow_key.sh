#!/bin/bash
# Add your Zillow (RapidAPI) key to the .env file (not committed to git)

if [ -z "$1" ]; then
    echo "Usage: ./add_zillow_key.sh YOUR_RAPIDAPI_KEY"
    echo ""
    echo "📝 To get your Zillow API access:"
    echo "1. Visit: https://rapidapi.com/zillow-com1/api/zillow"
    echo "2. Sign up for free account"
    echo "3. Subscribe to the Zillow API (free tier available)"
    echo "4. Get your RapidAPI key and run this script with it"
    exit 1
fi

# Check if .env file exists, create if not
if [ ! -f .env ]; then
    touch .env
fi

# Remove existing ZILLOW_API_KEY if it exists
sed -i '' '/^ZILLOW_API_KEY=/d' .env

# Add the new API key
echo "ZILLOW_API_KEY=$1" >> .env

echo "✅ Zillow API key added to .env file"
echo "🔒 API key is in .gitignore and won't be committed to git"
echo ""
echo "📝 To get your Zillow API access:"
echo "1. Visit: https://rapidapi.com/zillow-com1/api/zillow"
echo "2. Sign up for free account"
echo "3. Subscribe to the Zillow API (free tier available)"
echo "4. Get your RapidAPI key"
echo "5. Run: ./add_zillow_key.sh YOUR_RAPIDAPI_KEY"
echo ""
echo "⚠️  IMPORTANT: You must subscribe to the Zillow API on RapidAPI first!"
