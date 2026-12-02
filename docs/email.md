# Email setup

BeeWise sends email for collaborator invitations. Email is optional: if SMTP is not configured, invitations are still created and appear under "Pending Invitations", they just are not emailed.

Any SMTP provider works. This page covers the two most common choices.

| | Gmail | SendGrid |
|---|---|---|
| Good for | Local testing | Real use |
| Setup time | About 5 minutes | About 10 minutes |
| Needs | 2-Step Verification and an App Password | A free SendGrid account and an API key |
| Limit | 500 emails/day on a personal account | 100 emails/day on the free tier |
| Deliverability | First emails often land in spam | Better, especially with a verified domain |

Before sending more than a handful of emails a day, read [email-production.md](email-production.md).

## Settings

All settings go in `backend/.env`. Only the first three are required.

| Variable | Default | Notes |
|---|---|---|
| `SMTP_HOST` | none | For example `smtp.gmail.com` or `smtp.sendgrid.net` |
| `SMTP_USERNAME` | none | Your address for Gmail, the literal word `apikey` for SendGrid |
| `SMTP_PASSWORD` | none | Gmail App Password, or SendGrid API key |
| `SMTP_PORT` | `587` | |
| `SMTP_FROM_EMAIL` | `SMTP_USERNAME` | The address recipients see |
| `SMTP_FROM_NAME` | `BeeWise` | |
| `SMTP_USE_TLS` | `true` | |
| `FRONTEND_URL` | `http://localhost:3000` | Used to build the invitation link |

Restart the backend after changing `.env`, because the values are read at startup.

## Option A: Gmail

### 1. Turn on 2-Step Verification

Google only issues App Passwords to accounts with 2-Step Verification.

1. Go to https://myaccount.google.com/security.
2. Open **2-Step Verification** and turn it on, following the prompts.

### 2. Generate an App Password

1. Go to https://myaccount.google.com/apppasswords.
2. Create a password named `BeeWise`.
3. Copy the 16-character password straight away. Google does not show it again.

### 3. Configure

```bash
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your_email@gmail.com
SMTP_PASSWORD=abcdefghijklmnop        # the App Password, not your Google password
SMTP_FROM_EMAIL=your_email@gmail.com
SMTP_FROM_NAME=BeeWise
SMTP_USE_TLS=true
FRONTEND_URL=http://localhost:3000
```

### Gmail problems

**"The setting you are looking for is not available for your account"** on the App Passwords page
- 2-Step Verification is off. Turn it on, wait a few minutes and try again.
- On a Google Workspace account, the administrator may have disabled App Passwords. Ask them, or use a personal Gmail account or SendGrid.
- Check you are signed in to the right Google account. A private browser window helps.

**"Less secure app access" error**
- Do not enable that setting; Google has retired it. Use an App Password.

**Authentication fails**
- You are probably using your normal Google password. Use the App Password.

## Option B: SendGrid

### 1. Create an account

1. Sign up at https://sendgrid.com and verify your email address.
2. When asked about your use case, choose transactional email.

### 2. Verify a sender

1. Go to **Settings > Sender Authentication**.
2. For testing, use **Single Sender Verification**: add the address you will send from and confirm it by email.
3. For real use, authenticate your domain instead. See [email-production.md](email-production.md).

### 3. Create an API key

1. Go to **Settings > API Keys** and click **Create API Key**.
2. Give it a name and the **Mail Send** permission.
3. Copy the key straight away. It starts with `SG.` and is not shown again.

### 4. Configure

```bash
SMTP_HOST=smtp.sendgrid.net
SMTP_PORT=587
SMTP_USERNAME=apikey                  # exactly this word, not your email
SMTP_PASSWORD=SG.your_api_key_here
SMTP_FROM_EMAIL=you@example.com       # the sender you verified
SMTP_FROM_NAME=BeeWise
SMTP_USE_TLS=true
FRONTEND_URL=http://localhost:3000
```

### SendGrid problems

- `SMTP_USERNAME` must be the literal string `apikey`, in lowercase.
- The API key needs the **Mail Send** permission. Create a new key if unsure.
- `SMTP_FROM_EMAIL` must be a verified sender.
- The **Activity** page in the SendGrid dashboard shows what happened to each email.

## Send a test invitation

1. Restart the backend.
2. Open the Profile page (`/profile`).
3. Enter a collaborator's email, choose the access level and relationship type, and click **Invite Collaborator**.
4. Check the backend log. Success looks like `Invitation email sent to ...`; a failure logs `Failed to send invitation email`.
5. Check the recipient's inbox and spam folder.

## General troubleshooting

**Nothing is sent**
- Confirm the settings are in `backend/.env` (not the repository root) and that you restarted the backend.
- Look for typos in the address, password or key.

**Test the SMTP login directly**

```python
import smtplib
server = smtplib.SMTP("smtp.gmail.com", 587)   # or smtp.sendgrid.net
server.starttls()
server.login("your_username", "your_password_or_api_key")
print("SMTP login works")
server.quit()
```

**Connection errors**
- Make sure outbound port 587 is not blocked by a firewall or your network.

**Email lands in spam**
- This is common for the first emails from a new sender. Mark it as not spam while testing.
- For real use you need domain authentication (SPF, DKIM and DMARC). See [email-production.md](email-production.md).
