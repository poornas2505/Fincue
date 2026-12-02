# OAuth Setup Guide for Production

## Why OAuth is Needed

Many major banks require **OAuth authentication** instead of username/password:
- **Chase** - OAuth required
- **Bank of America** - OAuth required  
- **Wells Fargo** - OAuth required
- **Capital One** - OAuth required
- **American Express** - OAuth required
- Many credit unions - OAuth required

**Without OAuth configured:**
- ❌ Users can't connect to these institutions
- ❌ Plaid Link will show errors
- ✅ Only smaller, non-OAuth banks will work

---

## Current Setup

**For sandbox testing**, OAuth is currently **disabled**:
```bash
# backend/.env
#PLAID_REDIRECT_URI=http://localhost:3000/oauth-callback  ← Commented out
```

This allows testing with simple test credentials (`user_good` / `pass_good`).

---

## Enable OAuth for Production

### Step 1: Configure Plaid Dashboard

1. **Log in** to Plaid Dashboard: https://dashboard.plaid.com
2. Go to: **Team Settings → API**
3. Scroll to: **"Allowed redirect URIs"**
4. Add your redirect URIs:

   **For Development:**
   ```
   http://localhost:3000/oauth-callback
   ```

   **For Production:**
   ```
   https://yourdomain.com/oauth-callback
   ```

5. Click **"Save Changes"**

⚠️ **Important:** The URI must **exactly match** what you set in `.env`

---

### Step 2: Update Backend `.env`

Uncomment and set the redirect URI:

```bash
# backend/.env

# Development
PLAID_REDIRECT_URI=http://localhost:3000/oauth-callback

# Production (when deployed)
PLAID_REDIRECT_URI=https://yourdomain.com/oauth-callback
```

**Restart backend** after changing `.env`:
```bash
cd backend
source venv/bin/activate
uvicorn app.main:app --reload
```

---

### Step 3: Frontend OAuth Callback (Already Implemented)

The OAuth callback page is already created at:
```
frontend/app/oauth-callback/page.tsx
```

**What it does:**
1. Receives OAuth callback from Plaid
2. Passes `oauth_state_id` back to Plaid Link
3. Closes the popup window
4. Redirects user back to accounts page

**How it works:**
```
User clicks "Connect Chase" 
  → Plaid Link opens Chase.com in popup
  → User logs into Chase
  → Chase redirects to: yourdomain.com/oauth-callback?oauth_state_id=xxx
  → Callback page sends message to parent window
  → Plaid Link completes the connection
  → Popup closes automatically
```

---

## Testing OAuth Flow

### Test in Sandbox

1. **Enable OAuth redirect** in `.env`:
   ```bash
   PLAID_REDIRECT_URI=http://localhost:3000/oauth-callback
   ```

2. **Add to Plaid Dashboard:**
   - Go to: https://dashboard.plaid.com/team/api
   - Add: `http://localhost:3000/oauth-callback`

3. **Restart backend**

4. **Test with OAuth-enabled sandbox bank:**
   - Institution: **"Platypus Bank (OAuth)"**
   - Username: `user_good`
   - Password: `pass_good`

---

## Production Deployment

### Frontend (Vercel/Netlify)

1. Deploy frontend to: `https://yourdomain.com`
2. OAuth callback will be: `https://yourdomain.com/oauth-callback`

### Backend (Heroku/AWS/Railway)

Update `.env` in production:
```bash
PLAID_ENV=development  # or production
PLAID_REDIRECT_URI=https://yourdomain.com/oauth-callback
```

### Plaid Dashboard

1. Switch to **Development** or **Production** environment
2. Add production redirect URI:
   ```
   https://yourdomain.com/oauth-callback
   ```

---

## Security Considerations

### ✅ OAuth is Secure Because:

1. **No credentials stored** - User logs in directly with their bank
2. **Popup window** - Isolated from your app
3. **State verification** - Plaid verifies the OAuth state
4. **HTTPS required** - In production, must use HTTPS
5. **One-time use** - OAuth tokens expire after use

### 🔒 Best Practices:

1. **Always use HTTPS in production**
   ```bash
   # Production only
   PLAID_REDIRECT_URI=https://yourdomain.com/oauth-callback  # ✅
   # NOT http://yourdomain.com/oauth-callback  # ❌
   ```

2. **Whitelist only your domains** in Plaid dashboard
   - ✅ `https://yourdomain.com/oauth-callback`
   - ❌ Don't add `http://*` or wildcards

3. **Keep redirect URI private** - Don't expose in client-side code (it's server-side only)

---

## Troubleshooting

### Error: "OAuth redirect URI must be configured"

**Cause:** Redirect URI not added to Plaid dashboard

**Fix:**
1. Go to https://dashboard.plaid.com/team/api
2. Add your redirect URI under "Allowed redirect URIs"
3. Make sure it **exactly matches** your `.env` setting

---

### Error: "Invalid redirect URI"

**Cause:** Mismatch between `.env` and Plaid dashboard

**Fix:**
```bash
# backend/.env
PLAID_REDIRECT_URI=http://localhost:3000/oauth-callback

# Must EXACTLY match in Plaid dashboard
```

---

### OAuth popup blocked

**Cause:** Browser blocking popups

**Fix:**
- Tell users to allow popups for your domain
- Or use Plaid's redirect mode instead (no popup)

To enable redirect mode, update `PlaidLink.tsx`:
```typescript
const config = {
  token: linkToken,
  onSuccess: onPlaidSuccess,
  onExit: onExit,
  // Add this to use redirect instead of popup:
  // oauth_nonce: crypto.randomUUID(),
  // receivedRedirectUri: window.location.href,
}
```

---

### OAuth works locally but fails in production

**Checklist:**
- [ ] Production redirect URI added to Plaid dashboard
- [ ] Using HTTPS in production (not HTTP)
- [ ] `.env` updated with production redirect URI
- [ ] Backend restarted after `.env` change
- [ ] CORS configured to allow production domain

---

## Testing Matrix

| Environment | Redirect URI | Plaid Dashboard Setting | OAuth Banks |
|-------------|--------------|------------------------|-------------|
| **Local Dev (OAuth disabled)** | `#PLAID_REDIRECT_URI=...` | Not needed | ❌ Won't work |
| **Local Dev (OAuth enabled)** | `http://localhost:3000/oauth-callback` | Added to sandbox | ✅ Works |
| **Production** | `https://yourdomain.com/oauth-callback` | Added to production | ✅ Works |

---

## Quick Commands

### Enable OAuth (Development)
```bash
# 1. Uncomment in .env
cd backend
sed -i '' 's/#PLAID_REDIRECT_URI=/PLAID_REDIRECT_URI=/' .env

# 2. Restart backend
./stop.sh && ./dev.sh
```

### Disable OAuth (Testing)
```bash
# 1. Comment in .env
cd backend
sed -i '' 's/^PLAID_REDIRECT_URI=/#PLAID_REDIRECT_URI=/' .env

# 2. Restart backend
./stop.sh && ./dev.sh
```

---

## Summary

**For Sandbox Testing NOW:**
- ✅ OAuth disabled (works with test credentials)
- ✅ No setup needed

**For Production LATER:**
- ⚠️ OAuth required for major banks
- ⚠️ Must configure redirect URI in Plaid dashboard
- ⚠️ Must uncomment `PLAID_REDIRECT_URI` in `.env`
- ✅ OAuth callback page already implemented

**When you're ready for production, just:**
1. Add redirect URI to Plaid dashboard
2. Uncomment `PLAID_REDIRECT_URI` in `.env`
3. Restart backend
4. Test with OAuth banks

That's it! 🎉

