# Email in production

[email.md](email.md) gets a first invitation email sent. This page covers what else you need once BeeWise sends email regularly (more than a few a day) to people other than yourself. Start with the checklist, then use the numbered sections for detail.

## Checklist

**Must have**
- [ ] A dedicated email provider (SendGrid, Mailgun or AWS SES), not a personal Gmail account
- [ ] Domain authentication: SPF, DKIM and DMARC records in DNS (section 2). Without them most email is treated as spam.
- [ ] SMTP credentials set in `backend/.env`
- [ ] A delivery test showing email reaches the inbox, not spam

**Should have**
- [ ] Rate limiting, to prevent abuse (section 3)
- [ ] An email queue, so sending does not block requests (section 4)
- [ ] Monitoring of delivery rates, bounces and errors (section 5)
- [ ] Retry logic for temporary failures (section 8)

**Nice to have**
- [ ] Alerts on email failures
- [ ] A backup provider
- [ ] Stored email send history

What BeeWise does today: sends over SMTP with HTML and plain text templates, validates addresses, and keeps working if an email fails. Rate limiting, queued sending, retries and monitoring are not built yet.

---

## 1. **Email Service Provider Selection**

### ❌ Don't Use Personal Gmail/Outlook Accounts
- **Gmail**: Limited to 500 emails/day (personal) or 2000/day (Google Workspace)
- **Outlook**: Limited to 300 emails/day
- **Risk**: Account suspension, IP blacklisting, poor deliverability

### ✅ Recommended Providers for Production

#### **SendGrid** (Recommended for small-medium volume)
- **Free Tier**: 100 emails/day forever
- **Paid**: $19.95/month for 50,000 emails
- **Pros**: Easy setup, good deliverability, analytics dashboard
- **Setup**: Use API key as password, username: `apikey`

#### **Mailgun** (Good for developers)
- **Free Tier**: 5,000 emails/month (first 3 months)
- **Paid**: $35/month for 50,000 emails
- **Pros**: Developer-friendly, good API, detailed logs
- **Setup**: Use SMTP credentials from dashboard

#### **AWS SES** (Most cost-effective at scale)
- **Free Tier**: 62,000 emails/month (if on EC2)
- **Paid**: $0.10 per 1,000 emails
- **Pros**: Very cheap, highly scalable, reliable
- **Cons**: Requires AWS account, more complex setup

#### **Postmark** (Best deliverability)
- **Paid**: $15/month for 10,000 emails
- **Pros**: Excellent deliverability, great for transactional emails
- **Cons**: More expensive, focused on transactional emails

---

## 2. **Domain Authentication (Critical for Deliverability)**

### SPF Record
Add to your DNS:
```
TXT record: v=spf1 include:sendgrid.net ~all
(Replace sendgrid.net with your provider's SPF)
```

### DKIM Record
- Get DKIM keys from your email provider
- Add to DNS as TXT records
- Verifies email authenticity

### DMARC Record
Add to your DNS:
```
TXT record: v=DMARC1; p=quarantine; rua=mailto:dmarc@yourdomain.com
```
- Prevents email spoofing
- Provides reporting on email authentication

### Why This Matters:
- **Without authentication**: Emails go to spam (60-80% spam rate)
- **With authentication**: Emails reach inbox (95%+ deliverability)
- **Required by**: Gmail, Outlook, Yahoo, and most email providers

---

## 3. **Rate Limiting & Throttling**

### Implement Rate Limiting
```python
# Example: Limit to 10 emails per minute per user
from collections import defaultdict
from datetime import datetime, timedelta

email_rate_limiter = defaultdict(list)

def can_send_email(user_id: str, max_per_minute: int = 10) -> bool:
    now = datetime.utcnow()
    user_emails = email_rate_limiter[user_id]
    # Remove emails older than 1 minute
    user_emails[:] = [ts for ts in user_emails if now - ts < timedelta(minutes=1)]
    return len(user_emails) < max_per_minute
```

### Why:
- Prevents abuse
- Protects your email reputation
- Avoids provider rate limits

---

## 4. **Email Queue System (Recommended)**

### Use Celery/Background Tasks
Don't send emails synchronously in request handlers:

```python
# Bad: Blocks request
email_service.send_collaborator_invitation(...)

# Good: Queue for background processing
from app.worker import send_invitation_email_task
send_invitation_email_task.delay(invitation_id)
```

### Benefits:
- Faster API responses
- Retry failed emails automatically
- Better error handling
- Can batch emails

---

## 5. **Email Monitoring & Logging**

### Track These Metrics:
- **Delivery Rate**: Should be >95%
- **Open Rate**: Track if emails are being read
- **Bounce Rate**: Should be <5%
- **Spam Complaints**: Should be <0.1%

### Logging Requirements:
```python
# Log all email attempts
logger.info(f"Email sent: {to_email}, subject: {subject}, provider: {provider}")
logger.error(f"Email failed: {to_email}, error: {error}")
```

### Set Up Alerts:
- Alert if delivery rate drops below 90%
- Alert if bounce rate exceeds 10%
- Alert if spam complaints exceed 0.5%

---

## 6. **Email Content Best Practices**

### Required Elements:
- ✅ **Unsubscribe link** (if sending marketing emails)
- ✅ **Plain text version** (already implemented)
- ✅ **Valid "From" address** (must match authenticated domain)
- ✅ **Clear subject line** (avoid spam trigger words)

### Spam Trigger Words to Avoid:
- "Free", "Act now", "Limited time", "Click here"
- Use: "Invitation", "Collaboration request", "Account update"

### HTML Email Requirements:
- ✅ Responsive design (mobile-friendly)
- ✅ Alt text for images
- ✅ Not too image-heavy (text-to-image ratio >80%)
- ✅ Valid HTML structure

---

## 7. **Compliance Requirements**

### CAN-SPAM Act (US):
- ✅ Include physical mailing address
- ✅ Include clear "From" information
- ✅ Provide unsubscribe mechanism
- ✅ Honor unsubscribe requests within 10 days

### GDPR (EU):
- ✅ Get explicit consent before sending
- ✅ Allow users to opt-out
- ✅ Provide data deletion option
- ✅ Document consent

### For This Application:
Since these are transactional emails (invitations), you're generally exempt from most marketing email requirements, but still need:
- Clear sender identification
- Valid reply-to address
- Ability to decline invitation

---

## 8. **Error Handling & Retry Logic**

### Implement Retry with Exponential Backoff:
```python
import time
from typing import Optional

def send_email_with_retry(to_email: str, subject: str, body: str, max_retries: int = 3) -> bool:
    for attempt in range(max_retries):
        try:
            if email_service.send_email(to_email, subject, body):
                return True
        except Exception as e:
            logger.warning(f"Email attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                time.sleep(wait_time)
    return False
```

### Handle These Errors:
- **Temporary failures**: Retry (network issues, rate limits)
- **Permanent failures**: Don't retry (invalid email, blocked domain)
- **Bounces**: Remove from mailing list, log for review

---

## 9. **Security Considerations**

### Protect SMTP Credentials:
- ✅ Never commit credentials to git
- ✅ Use environment variables (already implemented)
- ✅ Rotate passwords regularly (every 90 days)
- ✅ Use API keys instead of passwords when possible

### Email Injection Prevention:
- ✅ Validate email addresses (already using EmailStr)
- ✅ Sanitize email content
- ✅ Use parameterized email templates

### Rate Limiting:
- ✅ Limit emails per user per day
- ✅ Limit emails per IP address
- ✅ Implement CAPTCHA for public endpoints (if needed)

---

## 10. **Cost Estimation**

### At 4+ emails/day (120+ emails/month):

| Provider | Monthly Cost | Notes |
|----------|-------------|-------|
| **SendGrid Free** | $0 | Up to 100/day, perfect for this volume |
| **Mailgun** | $0-35 | Free tier covers first 3 months |
| **AWS SES** | $0.01 | ~$0.10 per 1,000 emails |
| **Postmark** | $15 | Overkill for this volume |

### Recommendation:
**Start with SendGrid Free** - it covers your needs and scales easily.

---

## 11. **Testing Checklist**

Before going to production:

- [ ] Domain authentication (SPF, DKIM, DMARC) configured
- [ ] Test emails reach inbox (not spam)
- [ ] Email templates render correctly on mobile
- [ ] Unsubscribe/decline links work
- [ ] Error handling tested (invalid emails, network failures)
- [ ] Rate limiting tested
- [ ] Monitoring/alerts configured
- [ ] Backup email provider configured (optional)
- [ ] Email logs are being stored
- [ ] Bounce handling tested

---

## 12. **Provider Setup**

Step-by-step SendGrid and Gmail setup is in [email.md](email.md).

---

## 13. **Monitoring Dashboard**

Set up monitoring for:
- Daily email volume
- Delivery success rate
- Bounce rate
- Spam complaints
- Provider API errors

**Tools**:
- SendGrid: Built-in dashboard
- Mailgun: Built-in dashboard
- Custom: Log to database, create dashboard

---

## 14. **Emergency Procedures**

### If Emails Stop Working:
1. Check provider status page
2. Verify credentials haven't expired
3. Check rate limits haven't been exceeded
4. Review recent error logs
5. Test with a simple email

### If Deliverability Drops:
1. Check spam complaint rate
2. Review recent email content
3. Verify domain authentication still valid
4. Check if IP/domain is blacklisted
5. Contact provider support

---

**Remember**: Email deliverability is critical. Even if emails are sent successfully, they need to reach inboxes, not spam folders. Domain authentication is the #1 requirement for production email.

