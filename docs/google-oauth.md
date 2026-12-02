# Sign in with Google

Google sign-in is optional. Without it, signing in with an email and password still works. Once the three variables below are set, the **Continue with Google** button on the login page works too.

If you would rather be walked through this in a small GUI that writes the values to `backend/.env` for you, use the [App Setup tool](../app_setup/README.md).

## 1. Create a Google Cloud project

1. Open the [Google Cloud console](https://console.cloud.google.com/apis/credentials) and sign in.
2. Click the project dropdown at the top, then **New Project**.
3. Name it (for example `BeeWise`) and click **Create**.
4. Make sure the new project is selected in the dropdown.

## 2. Configure the OAuth consent screen

1. Go to **APIs & Services > OAuth consent screen**.
2. Choose **External** (or **Internal** if you use Google Workspace and only want your own organization).
3. Fill in the app name, user support email and developer contact email.
4. Save through the scopes step. The default scopes are enough.
5. While the app is in testing mode, add your own Google account as a **test user**. Only test users can sign in until the app is published.

## 3. Create the OAuth client

1. Go to **APIs & Services > Credentials**.
2. Click **Create Credentials > OAuth client ID**.
3. Application type: **Web application**. Name it anything, for example `BeeWise Web Client`.
4. Under **Authorized redirect URIs**, add:
   ```
   http://localhost:8000/auth/google/callback
   ```
5. Click **Create**, then copy the **Client ID** and **Client Secret**.

## 4. Configure BeeWise

Add the credentials to `backend/.env`:

```env
GOOGLE_CLIENT_ID=your_google_client_id_here
GOOGLE_CLIENT_SECRET=your_google_client_secret_here
GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback
```

Restart the backend so it picks up the new values (`./stop.sh` then `./start.sh`, or restart `uvicorn`).

## 5. Test it

1. Check the backend sees the credentials:
   ```bash
   curl http://localhost:8000/auth/google
   ```
   This should return JSON containing an `authorization_url`, not an error.
2. Open http://localhost:3000 and click **Continue with Google**.
3. Sign in on Google's consent screen. You should land back in BeeWise, signed in.

## How it works

1. The user clicks **Continue with Google**. The backend creates a random `state` and a PKCE verifier, keeps them in a 10 minute HttpOnly cookie, and sends the browser to Google's consent screen.
2. Google redirects back to `/auth/google/callback` with an authorization code and the `state`. The backend rejects the callback unless the `state` matches the cookie, which stops a sign-in started in someone else's browser from being finished in yours.
3. The backend exchanges the code (with the PKCE verifier) for the user's profile (email, name, picture and Google ID). Sign-in is refused unless Google reports the email as verified.
4. A returning user is found by Google ID. Otherwise, if no account has that email, one is created. If an account with that email already exists, the Google identity is linked to it, so the same person never ends up with two accounts.
5. The backend redirects to the frontend with a single-use code that is valid for 60 seconds. The frontend sends it to `POST /auth/google/exchange` and receives the same access and refresh tokens as email and password sign-in. No token appears in a URL.

The cookie is set by the backend, so the browser must reach `/auth/google` and `GOOGLE_REDIRECT_URI` on the same host name (for example both on `localhost:8000`).

## Production

1. In the Google Cloud console, add your production redirect URI to the OAuth client:
   ```
   https://yourdomain.com/auth/google/callback
   ```
2. Set the same value in your production environment:
   ```env
   GOOGLE_REDIRECT_URI=https://yourdomain.com/auth/google/callback
   ```
3. Publish the consent screen so people other than test users can sign in.

Keep the client secret out of version control (`backend/.env` is gitignored) and rotate it if it is ever exposed.

## Troubleshooting

| Error | What to check |
|---|---|
| "Google OAuth not configured" | The three variables are in `backend/.env`, and the backend was restarted after you added them. |
| "Invalid redirect URI" (`redirect_uri_mismatch`) | The URI in the Google console matches `GOOGLE_REDIRECT_URI` exactly, with no trailing slash or extra spaces. |
| "Access denied" | The user cancelled on Google's screen, or the account is not on the test users list while the app is in testing mode. |
| "Invalid client" | The Client ID and Client Secret were copied in full, with no extra spaces. |

If none of these fit, look at the backend output. With the convenience scripts that is `tail -f logs/backend.log`; otherwise it is the terminal running `uvicorn`.
