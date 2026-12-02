# BeeWise documentation

Start with the main [README](../README.md) for an overview and a quick start.

## Getting set up

| Guide | What it covers |
|---|---|
| [setup.md](setup.md) | Full local setup, verification and troubleshooting |
| [scripts.md](scripts.md) | The `start.sh`, `stop.sh`, `dev.sh` and `status.sh` helper scripts |
| [testing.md](testing.md) | Manual test scenarios with the Plaid sandbox |

## Optional features

| Guide | What it covers |
|---|---|
| [google-oauth.md](google-oauth.md) | Sign in with Google |
| [plaid-oauth.md](plaid-oauth.md) | OAuth bank connections through Plaid |
| [email.md](email.md) | Sending invitation emails with Gmail or SendGrid |
| [email-production.md](email-production.md) | What email needs before real use: domain authentication, limits, monitoring |
| [categorization.md](categorization.md) | Rule-based and AI transaction categorization |

## How it works

| Guide | What it covers |
|---|---|
| [architecture.md](architecture.md) | Components, data flow and database schema |
| [security.md](security.md) | Authentication, encryption, secrets and known gaps |
| [deployment.md](deployment.md) | Deploying to production |

## Elsewhere in the repository

- [backend/README.md](../backend/README.md), [frontend/README.md](../frontend/README.md) and [admin-frontend/README.md](../admin-frontend/README.md) describe each app.
- [app_setup/README.md](../app_setup/README.md) is a small GUI that writes Google OAuth settings to `backend/.env`.
- [site/](../site/README.md) holds the landing page.
