"""Email service for sending emails.

PRODUCTION REQUIREMENTS (4+ emails/day):
========================================
1. Use dedicated email service (SendGrid, Mailgun, AWS SES) - NOT personal Gmail
2. Set up domain authentication (SPF, DKIM, DMARC) - CRITICAL for deliverability
3. Implement rate limiting to prevent abuse
4. Use email queue (Celery) for async sending
5. Monitor delivery rates, bounces, spam complaints
6. Set up retry logic with exponential backoff
7. See docs/email-production.md for full guide

Current Status:
- ✅ SMTP support implemented
- ✅ HTML + plain text templates
- ✅ Error handling (graceful degradation)
- ⚠️ Needs: Domain auth, rate limiting, queue system, monitoring
"""
import html
import smtplib
from urllib.parse import quote
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional
import logging

from app.config import settings

logger = logging.getLogger(__name__)

# Longest sender name shown in an email. Matches the limit in app.schemas.
MAX_DISPLAY_NAME_LENGTH = 80


class EmailService:
    """Service for sending emails."""
    
    def __init__(self):
        self.smtp_host = settings.smtp_host
        self.smtp_port = settings.smtp_port
        self.smtp_username = settings.smtp_username
        self.smtp_password = settings.smtp_password
        self.smtp_from_email = settings.smtp_from_email or settings.smtp_username
        self.smtp_from_name = settings.smtp_from_name
        self.smtp_use_tls = settings.smtp_use_tls
        self.enabled = bool(self.smtp_host and self.smtp_username and self.smtp_password)
    
    def send_email(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: Optional[str] = None
    ) -> bool:
        """Send an email.
        
        Args:
            to_email: Recipient email address
            subject: Email subject
            html_body: HTML email body
            text_body: Plain text email body (optional, auto-generated from HTML if not provided)
            
        Returns:
            True if email was sent successfully, False otherwise
        """
        if not self.enabled:
            logger.warning("Email service is not configured. Skipping email send.")
            return False
        
        try:
            # Create message
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = f"{self.smtp_from_name} <{self.smtp_from_email}>"
            msg['To'] = to_email
            
            # Create text version if not provided
            if not text_body:
                # Simple HTML to text conversion (basic)
                import re
                text_body = re.sub(r'<[^>]+>', '', html_body)
                # Decode entities once, after tags are stripped, so escaped
                # user input shows as the literal characters the user typed.
                text_body = html.unescape(text_body).replace('\xa0', ' ')
            
            # Add both text and HTML parts
            part1 = MIMEText(text_body, 'plain')
            part2 = MIMEText(html_body, 'html')
            
            msg.attach(part1)
            msg.attach(part2)
            
            # Send email
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                if self.smtp_use_tls:
                    server.starttls()
                server.login(self.smtp_username, self.smtp_password)
                server.send_message(msg)
            
            logger.info(f"Email sent successfully to {to_email}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send email to {to_email}: {e}")
            return False
    
    def send_collaborator_invitation(
        self,
        to_email: str,
        owner_name: str,
        owner_first_name: Optional[str],
        access_level: str,
        relationship_type: Optional[str] = None,
        invitation_token: Optional[str] = None,
        invitation_code: Optional[str] = None
    ) -> bool:
        """Send a collaborator invitation email.
        
        Args:
            to_email: Email address of the collaborator
            owner_name: Name of the account owner
            owner_first_name: First name of the account owner (optional)
            access_level: Access level ('viewer' or 'editor')
            relationship_type: Relationship type (optional)
            
        Returns:
            True if email was sent successfully, False otherwise
        """
        # Everything interpolated into the HTML body below is escaped first.
        # Names are user-controlled, so raw interpolation would let a sender
        # inject links or markup into an email sent from our domain.
        owner_display_name = html.escape(
            (owner_first_name or owner_name or "a BeeWise user")[:MAX_DISPLAY_NAME_LENGTH]
        )
        
        access_description = "view and edit accounts" if access_level == "editor" else "view accounts"
        
        relationship_text = f" ({html.escape(relationship_type)})" if relationship_type else ""
        
        safe_code = html.escape(invitation_code or 'N/A')
        frontend_url = html.escape(settings.frontend_url)
        accept_url = html.escape(
            f"{settings.frontend_url}/accept-invitation?token={quote(invitation_token or '', safe='')}"
        )
        
        subject = f"You've been invited to collaborate on BeeWise"
        
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{
                    font-family: Arial, sans-serif;
                    line-height: 1.6;
                    color: #333;
                    max-width: 600px;
                    margin: 0 auto;
                    padding: 20px;
                }}
                .header {{
                    background-color: #4F46E5;
                    color: white;
                    padding: 20px;
                    text-align: center;
                    border-radius: 8px 8px 0 0;
                }}
                .content {{
                    background-color: #f9fafb;
                    padding: 30px;
                    border-radius: 0 0 8px 8px;
                }}
                .button {{
                    display: inline-block;
                    padding: 12px 24px;
                    background-color: #4F46E5;
                    color: white;
                    text-decoration: none;
                    border-radius: 6px;
                    margin-top: 20px;
                }}
                .footer {{
                    margin-top: 30px;
                    padding-top: 20px;
                    border-top: 1px solid #e5e7eb;
                    font-size: 12px;
                    color: #6b7280;
                }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>🐝 BeeWise</h1>
            </div>
            <div class="content">
                <h2>You've been invited to collaborate!</h2>
                <p>Hello,</p>
                <p><strong>{owner_display_name}</strong>{relationship_text} has invited you to collaborate on their BeeWise account.</p>
                <p>You will have <strong>{access_description}</strong> access to their financial accounts.</p>
                <p>To accept this invitation, you can either:</p>
                <ol>
                    <li><strong>Click the link below</strong> (valid for 1 day)</li>
                    <li><strong>Use the code:</strong> <code style="background-color: #e5e7eb; padding: 4px 8px; border-radius: 4px; font-size: 18px; font-weight: bold;">{safe_code}</code> (valid for 5 minutes)</li>
                </ol>
                <p style="text-align: center;">
                    <a href="{accept_url}" class="button">Accept Invitation</a>
                </p>
                <p>If you don't have a BeeWise account yet, you can <a href="{frontend_url}">sign up here</a> first, then accept the invitation.</p>
                <div class="footer">
                    <p>This is an automated email from BeeWise. If you didn't expect this invitation, you can safely ignore this email.</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        return self.send_email(to_email, subject, html_body)

    def send_verification_email(self, to_email: str, verify_url: str, valid_hours: int) -> bool:
        """Send the link that confirms a password sign-up."""
        safe_url = html.escape(verify_url)
        subject = "Confirm your email for BeeWise"
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"></head>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333; max-width: 600px; margin: 0 auto; padding: 20px;">
            <h1 style="background-color: #4F46E5; color: white; padding: 20px; text-align: center; border-radius: 8px;">🐝 BeeWise</h1>
            <h2>Confirm your email</h2>
            <p>Someone signed up for BeeWise with this email address. If that was you, open the link below and enter the password you chose to finish creating your account.</p>
            <p style="text-align: center;">
                <a href="{safe_url}" style="display: inline-block; padding: 12px 24px; background-color: #4F46E5; color: white; text-decoration: none; border-radius: 6px;">Confirm my email</a>
            </p>
            <p>Or paste this address into your browser: {safe_url}</p>
            <p>The link works once and is valid for {valid_hours} hours.</p>
            <p style="font-size: 12px; color: #6b7280;">If you did not sign up, ignore this email. No account exists until the link is confirmed with the sign-up password.</p>
        </body>
        </html>
        """
        text_body = (
            "Confirm your email for BeeWise\n\n"
            "Someone signed up for BeeWise with this email address. If that was you, open "
            "this link and enter the password you chose to finish creating your account:\n\n"
            f"{verify_url}\n\n"
            f"The link works once and is valid for {valid_hours} hours.\n\n"
            "If you did not sign up, ignore this email. No account exists until the link "
            "is confirmed with the sign-up password.\n"
        )
        return self.send_email(to_email, subject, html_body, text_body)

    def send_already_registered_email(self, to_email: str, sign_in_url: str) -> bool:
        """Tell the owner of an address that someone tried to sign up with it again."""
        safe_url = html.escape(sign_in_url)
        subject = "You already have a BeeWise account"
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"></head>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333; max-width: 600px; margin: 0 auto; padding: 20px;">
            <h1 style="background-color: #4F46E5; color: white; padding: 20px; text-align: center; border-radius: 8px;">🐝 BeeWise</h1>
            <h2>You already have an account</h2>
            <p>Someone tried to sign up for BeeWise with this email address, which already has an account. Nothing was changed.</p>
            <p>If that was you, <a href="{safe_url}">sign in here</a> with your password or with Google.</p>
            <p style="font-size: 12px; color: #6b7280;">If it was not you, you can ignore this email. Your account is unaffected.</p>
        </body>
        </html>
        """
        text_body = (
            "You already have a BeeWise account\n\n"
            "Someone tried to sign up for BeeWise with this email address, which already "
            "has an account. Nothing was changed.\n\n"
            f"If that was you, sign in at {sign_in_url} with your password or with Google.\n\n"
            "If it was not you, you can ignore this email. Your account is unaffected.\n"
        )
        return self.send_email(to_email, subject, html_body, text_body)


# Create a singleton instance
email_service = EmailService()

