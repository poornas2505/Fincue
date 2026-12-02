# Transaction Categorization System

## Overview

BeeWise now includes an intelligent **hybrid categorization system** that automatically categorizes your transactions using:

1. **Rule-based categorization** (50+ common merchants) - Free, instant
2. **AI-powered categorization** (OpenAI) - For unknown merchants, requires API key

## Features

- ✅ **Auto-categorization** on transaction sync
- ✅ **Consistent taxonomy** with 19 predefined categories
- ✅ **Hybrid approach** - uses free rules first, AI only when needed
- ✅ **Configurable** via `.env` file
- ✅ **Cost-effective** - ~$0.01 to categorize 500 transactions
- ✅ **Backfill script** to categorize existing transactions

## Standard Categories

```
Food & Dining          Groceries            Transportation
Shopping               Entertainment        Bills & Utilities
Healthcare             Travel               Gas & Fuel
Home & Garden          Fitness & Sports     Education
Personal Care          Gifts & Donations    Fees & Charges
Transfer               Income               Refund
Other
```

## Setup

### 1. Add Configuration to `.env`

Add these lines to your `backend/.env` file:

```bash
# OpenAI (for transaction categorization only)
OPENAI_API_KEY=sk-your-api-key-here
OPENAI_MODEL=gpt-4o-mini
ENABLE_AI_CATEGORIZATION=true
```

AI categorization is **off by default**. When it is on, the merchant name, description and amount of each transaction that no built-in rule matches are sent to OpenAI. Merchant text can contain people's names, for example in Zelle descriptors. The category that comes back is remembered per merchant name and reused for every user of this installation.

**Get your API key:** https://platform.openai.com/api-keys

### 2. Install Dependencies (Already Done)

```bash
cd backend
source venv/bin/activate
pip install openai==1.54.0
```

### 3. Categorize Existing Transactions

Run the backfill script to categorize your existing 496 transactions:

```bash
cd backend
source venv/bin/activate

# Preview what will happen (no changes)
python3 scripts/backfill_categories.py --dry-run

# Categorize all transactions
python3 scripts/backfill_categories.py

# Test on a small batch first (optional)
python3 scripts/backfill_categories.py --limit 50
```

## How It Works

### For New Transactions

When transactions are synced from Plaid, they're automatically categorized:

1. **Check Plaid categories** - If Plaid provides a category, map it to our taxonomy
2. **Try rule-based** - Check against 50+ merchant patterns (free, instant)
3. **Use AI** - If no rule matches and AI is enabled, use OpenAI (costs ~$0.0001 per transaction)
4. **Fallback** - If all else fails, categorize as "Other"

### Cost Estimates

**Using `gpt-4o-mini` (recommended):**
- ~$0.15 per 1M input tokens
- ~$0.60 per 1M output tokens
- **~$0.0001 per transaction** (1/10th of a cent)
- **500 transactions ≈ $0.05** (5 cents)

**Actual cost is usually lower** because:
- 60-80% of transactions match rule-based patterns (free)
- Only unknown merchants use AI

## Configuration Options

### Enable/Disable AI Categorization

```bash
# In .env file
ENABLE_AI_CATEGORIZATION=true   # Enable AI for unknown merchants
ENABLE_AI_CATEGORIZATION=false  # Use only rule-based (free)
```

### Choose Different AI Model

```bash
# Recommended (default): Fast and cheap
OPENAI_MODEL=gpt-4o-mini

# More accurate but 10x more expensive
OPENAI_MODEL=gpt-4o

# Cheapest but older
OPENAI_MODEL=gpt-3.5-turbo
```

## Backfill Script Options

```bash
# Preview changes without saving
python3 scripts/backfill_categories.py --dry-run

# Process only first N transactions (for testing)
python3 scripts/backfill_categories.py --limit 100

# Process all transactions
python3 scripts/backfill_categories.py
```

## Supported Merchants (Rule-Based)

The system recognizes 50+ common merchants including:

**Food & Dining:** Starbucks, McDonald's, Chipotle, Pizza places, etc.  
**Groceries:** Whole Foods, Trader Joe's, Walmart, Target, Costco, etc.  
**Transportation:** Uber, Lyft, Transit systems, Parking, etc.  
**Gas & Fuel:** Shell, Chevron, Exxon, BP, etc.  
**Shopping:** Amazon, eBay, Apple Store, etc.  
**Entertainment:** Netflix, Spotify, Movie theaters, Gaming platforms, etc.  
**Travel:** Airlines, Hotels, Airbnb, etc.  
**Healthcare:** CVS, Walgreens, Medical facilities, etc.  
**Fitness:** Gyms, Peloton, etc.  
**Bills:** Electric, Water, Phone, Internet, Insurance, etc.

## Security & Privacy

- ✅ **API key stored securely** in `.env` (never committed to git)
- ✅ **Categorization only** - AI is not used for any other purpose
- ✅ **Minimal data sent** - Only merchant name and amount sent to OpenAI
- ✅ **No PII** - Account numbers, personal info never sent

## Troubleshooting

### "OpenAI client not initialized"

Make sure you've:
1. Added `OPENAI_API_KEY` to `backend/.env`
2. Restarted your backend server

### Categories still showing as empty

1. Check if AI categorization is enabled: `ENABLE_AI_CATEGORIZATION=true`
2. Run the backfill script: `python3 scripts/backfill_categories.py`
3. Sync your transactions again from the UI

### Costs too high

1. Set `ENABLE_AI_CATEGORIZATION=false` to use only free rule-based
2. Most transactions should match rules anyway (check backfill output)
3. Consider using `gpt-3.5-turbo` for lower costs (but less accurate)

## Example Output

```bash
$ python3 scripts/backfill_categories.py

Found 496 transactions to categorize

Progress: 10/496 (2%)
  [rule] Starbucks                                -> Food & Dining
  [rule] McDonald's                               -> Food & Dining
  [rule] Uber                                     -> Transportation
  [AI]   Local Coffee Shop                       -> Food & Dining
  [rule] Shell                                    -> Gas & Fuel
  ...

✓ Successfully categorized 496 transactions!

Summary:
  Total processed: 496
  Rule-based: 387 (free)
  AI-based: 109 (~$0.0109 estimated cost)
  Errors: 0
```

## Next Steps

After categorization, you can:
- ✅ View category breakdowns in the Insights page
- ✅ See spending by category in charts
- ✅ Filter transactions by category
- ✅ Track spending trends over time

---

**Questions?** Check the main [README](../README.md) or your backend logs.


