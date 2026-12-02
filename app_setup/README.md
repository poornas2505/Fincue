# App Setup

A small GUI tool that guides you through configuring BeeWise (e.g. **Google OAuth**) step by step and writes the required variables to the backend `.env` file. It works on **Windows**, **Linux**, and **macOS**.

## Prerequisites

- **Node.js** (v18 or later). Install from [nodejs.org](https://nodejs.org/) or your package manager:
  - **Windows:** Download the LTS installer from nodejs.org, or use `winget install OpenJS.NodeJS.LTS`
  - **macOS:** `brew install node` or download from nodejs.org
  - **Linux:** `sudo apt install nodejs npm` (Debian/Ubuntu), `sudo dnf install nodejs` (Fedora), or download from nodejs.org

## How to run (any OS)

### 1. Open a terminal

- **Windows:** Press `Win + R`, type `cmd` or `powershell`, press Enter. Or open **Command Prompt** / **PowerShell** from the Start menu. To use the repo folder: `cd path\to\beewise` (use your actual path, e.g. `cd C:\Users\YourName\Documents\repos\beewise`).
- **macOS:** Open **Terminal** (Spotlight: `Cmd + Space`, type “Terminal”) or **iTerm**. Then `cd path/to/beewise` (e.g. `cd ~/Documents/repos/beewise`).
- **Linux:** Open **Terminal** (e.g. `Ctrl + Alt + T` on Ubuntu). Then `cd path/to/beewise` (e.g. `cd ~/repos/beewise`).

### 2. Go into `app_setup` and install dependencies

```bash
cd app_setup
npm install
```

(Use the same `cd` on all platforms; use forward slashes on Linux/macOS and backslashes or forward slashes on Windows.)

### 3. Start the tool

```bash
npm start
```

- The server starts and **usually opens your default browser** to the setup page (e.g. http://localhost:3099).
- If the browser does **not** open automatically, look at the terminal for a line like `App Setup running at http://localhost:3099` and open that URL in your browser yourself.

### 4. Use a different port (optional)

- **Windows (PowerShell):** `$env:APP_SETUP_PORT=3100; npm start`
- **Windows (Command Prompt):** `set APP_SETUP_PORT=3100 && npm start`
- **macOS / Linux:** `APP_SETUP_PORT=3100 npm start`

### 5. Stop the tool

Press **Ctrl + C** in the terminal (Windows, Linux, or macOS) to stop the server.

## What it does

1. **Step-by-step instructions** – Shows exactly what to do in Google Cloud Console (create project, OAuth consent screen, credentials, redirect URI).
2. **Two ways to add credentials**  
   - **Upload JSON** – Download the OAuth client JSON from Google and upload it here. The tool parses it and fills the form.  
   - **Enter manually** – Type or paste Client ID, Client secret, and (optionally) Redirect URI.
3. **Save to .env** – Writes `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` to `backend/.env`. If the file or variables don’t exist, they are created.

After saving, restart your BeeWise backend so it picks up the new values.

The tool listens on `127.0.0.1` only and refuses requests that do not come from
its own page on `localhost`, because it writes secrets to `backend/.env`. Open it
on the computer that runs it. Stop it with Ctrl + C when you are done.

## Backend .env path

The tool updates:

- `backend/.env` (relative to the repo root, i.e. the parent of `app_setup`).

If you run `app_setup` from a different location, the path is still `../backend/.env` relative to the `app_setup` folder.
