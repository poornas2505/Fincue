# Testing Guide

Manual testing scenarios for BeeWise MVP.

## Prerequisites

- Backend running on http://localhost:8000
- Frontend running on http://localhost:3000
- Plaid Sandbox credentials configured

## Test Credentials (Plaid Sandbox)

### Standard Test Account
- Institution: Search for "Platypus" or "Chase"
- Username: `user_good`
- Password: `pass_good`
- MFA Code: `1234`

### Investment Account
- Institution: Search for "Vanguard" or "Fidelity"
- Username: `user_good`
- Password: `pass_good`

### Error Cases
- Username: `user_bad` → simulates login error
- Username: `user_custom` → allows custom responses

## Test Scenarios

### 1. Link Flow - Basic

**Objective**: Connect a bank account successfully

**Steps**:
1. Open http://localhost:3000
2. Click "Connect Account"
3. Search for "Platypus"
4. Enter `user_good` / `pass_good`
5. Select all accounts
6. Complete flow

**Expected**:
- ✅ Success message shown
- ✅ Account appears in Accounts page
- ✅ Balance displayed
- ✅ Backend logs show Item created

### 2. Duplicate Prevention - Item Level

**Objective**: Verify same institution cannot be linked twice

**Steps**:
1. Link "Platypus" with `user_good`
2. Try to link "Platypus" again with same credentials

**Expected**:
- ✅ Error message: "Already connected"
- ✅ Suggestion to use Update mode
- ✅ No duplicate Item in database

### 3. Duplicate Prevention - Account Level

**Objective**: Verify same account cannot be added from different Item

**Steps**:
1. Link "Platypus" Account A
2. Try linking same account via different flow

**Expected**:
- ✅ Blocked before token exchange
- ✅ Error details show account mask/name

### 4. Transaction Sync

**Objective**: Sync transactions successfully

**Steps**:
1. Connect account (if not already)
2. In Accounts page, note the Item ID
3. Call sync endpoint via API or add UI button:
   ```bash
   curl -X POST http://localhost:8000/sync/transactions \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"item_id":"ITEM_ID","backfill_days":90}'
   ```
4. Go to Activity page

**Expected**:
- ✅ Response shows added/modified counts
- ✅ Transactions appear in Activity feed
- ✅ Merchants normalized (e.g., "AMZN*" → "Amazon")
- ✅ Amounts signed correctly (expenses negative)

### 5. Transaction Sync - Idempotency

**Objective**: Verify sync can run multiple times safely

**Steps**:
1. Run transaction sync
2. Note count of added transactions
3. Run sync again immediately

**Expected**:
- ✅ Second sync: 0 added, N modified (or 0 if unchanged)
- ✅ No duplicate transactions in DB
- ✅ Total transaction count unchanged

### 6. Investment Sync

**Objective**: Sync holdings and investment transactions

**Steps**:
1. Connect investment account (e.g., Vanguard)
2. Run investment sync:
   ```bash
   curl -X POST http://localhost:8000/sync/investments \
     -H "Authorization: Bearer YOUR_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"item_id":"ITEM_ID","force_refresh":false}'
   ```
3. Go to Investments page

**Expected**:
- ✅ Holdings displayed with symbols
- ✅ Quantities and values shown
- ✅ Total portfolio value calculated
- ✅ Investment transactions populated

### 7. Overview Dashboard

**Objective**: Verify insights calculations

**Steps**:
1. Ensure transactions synced
2. Go to Overview page
3. Check displayed metrics

**Expected**:
- ✅ Total Cash shows sum of account balances
- ✅ Total Investments shows sum of holdings
- ✅ 30/90 day cashflow calculated
- ✅ Income positive, expenses negative
- ✅ Net cashflow = income - expenses
- ✅ Runway calculated if negative cashflow

### 8. Transaction Search/Filter

**Objective**: Test Activity page filters

**Steps**:
1. Go to Activity page
2. Enter merchant name in search (e.g., "Amazon")
3. Click Search

**Expected**:
- ✅ Results filtered by merchant
- ✅ Only matching transactions shown
- ✅ Clear filter shows all again

### 9. CSV Export

**Objective**: Export data successfully

**Steps**:
1. Go to Settings page
2. Click "Export Transactions"
3. Open downloaded CSV

**Expected**:
- ✅ CSV downloads
- ✅ Contains all transaction fields
- ✅ Opens in Excel/Numbers/Sheets
- ✅ Data matches UI

### 10. Item Removal

**Objective**: Disconnect account safely

**Steps**:
1. In Settings, find connected institution
2. Click "Disconnect"
3. Confirm

**Expected**:
- ✅ Confirmation dialog
- ✅ Item status → 'removed'
- ✅ Accounts marked inactive
- ✅ Historical data preserved
- ✅ Plaid Item removed via API

### 11. Webhook Handler

**Objective**: Process webhook correctly

**Steps**:
1. Trigger a webhook from the Plaid dashboard or the sandbox `/sandbox/item/fire_webhook` endpoint (needs a public `PLAID_WEBHOOK_URL`)
2. Check event_log table
3. Send an unsigned request and confirm it is refused:
   ```bash
   curl -i -X POST http://localhost:8000/webhooks/plaid \
     -H "Content-Type: application/json" \
     -d '{
       "webhook_type": "TRANSACTIONS",
       "webhook_code": "DEFAULT_UPDATE",
       "item_id": "test_item"
     }'
   ```

**Expected**:
- ✅ Webhook logged in event_log
- ✅ Response: 200 OK
- ✅ Job enqueued (if worker running)

### 12. Update Mode (Re-authentication)

**Objective**: Update existing connection

**Steps**:
1. Get existing Item ID
2. Create link token with update_mode=true
3. Complete Link flow

**Expected**:
- ✅ Link opens in update mode
- ✅ Only affected accounts shown
- ✅ Access token refreshed
- ✅ No duplicate Item created

## Edge Cases

### Pending → Posted Transaction

**Test**: 
1. Sync when transaction is pending
2. Sync again when posted

**Expected**: Single transaction record, updated status

### Transfer Detection

**Test**: 
1. Sync accounts A and B
2. Transfer $100 from A to B

**Expected**: Transactions linked with transfer_group_id

### Zero-balance Account

**Test**: Connect account with $0 balance

**Expected**: Account shown, balance $0.00

### Investment Account with No Holdings

**Test**: Connect new/empty investment account

**Expected**: Account shown, Holdings page shows 0 holdings

## Performance

### Large Transaction Sync

**Test**: Account with 2+ years of history

**Expected**:
- Sync completes in < 60 seconds
- Cursor properly maintained
- All transactions loaded

## Security

### Invalid JWT

**Test**: Call API with expired/invalid token

**Expected**: 401 Unauthorized

### Cross-user Access

**Test**: User A tries to access User B's Item

**Expected**: 404 Not Found (item doesn't exist for user)

### SQL Injection

**Test**: Search with `'; DROP TABLE txns; --`

**Expected**: Treated as literal string, no error

## Observability

**Check**:
- ✅ All actions logged in event_log
- ✅ Error messages helpful
- ✅ API docs at /docs work
- ✅ Health check at /health returns OK

## Common Issues

### "Invalid Link token"
- Token expired (30 min TTL)
- Regenerate and try again

### "No transactions"
- Sync not run yet
- Run POST /sync/transactions

### "Connection refused"
- Backend not running
- Check port 8000

### Plaid errors
- Check Plaid dashboard logs
- Verify credentials in .env
- Ensure using Sandbox environment

## Success Criteria

For MVP acceptance:
- ✅ All basic scenarios pass
- ✅ Duplicate prevention works
- ✅ Sync is idempotent
- ✅ Data accurate vs Plaid sandbox
- ✅ CSV exports functional
- ✅ No SQL errors in logs
- ✅ UI responsive and clear

