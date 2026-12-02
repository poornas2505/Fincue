/**
 * app_setup - GUI server for step-by-step setup (Google OAuth, etc.)
 * Serves the UI and provides an API to update backend/.env.
 */
const express = require('express')
const path = require('path')
const fs = require('fs')
// open v10+ is ESM; require() gives { default: fn } in Node
let openBrowser
try {
  const openPkg = require('open')
  openBrowser = openPkg.default || openPkg
} catch (_) {
  openBrowser = null
}

const app = express()
const PORT = process.env.APP_SETUP_PORT || 3099

// Resolve path to backend .env (repo root is parent of app_setup)
const BACKEND_ENV_PATH = path.resolve(__dirname, '..', 'backend', '.env')

app.use(express.json({ limit: '1mb' }))
app.use(express.static(path.join(__dirname, 'public')))

/** Get the .env path we use (generic display only; no absolute path in UI) */
app.get('/api/env-path', (req, res) => {
  res.json({
    displayPath: 'backend/.env',
    exists: fs.existsSync(BACKEND_ENV_PATH)
  })
})

/**
 * Update backend .env with the given key-value pairs.
 * Creates file if missing; updates or appends variables (no duplicate keys).
 */
function updateEnvFile(updates) {
  const keysToSet = new Set(Object.keys(updates))
  const lines = []

  if (fs.existsSync(BACKEND_ENV_PATH)) {
    const content = fs.readFileSync(BACKEND_ENV_PATH, 'utf8')
    for (const line of content.split(/\r?\n/)) {
      const match = line.match(/^([A-Za-z_][A-Za-z0-9_]*)=(.*)$/)
      if (match && keysToSet.has(match[1])) {
        continue // drop old value for keys we're setting
      }
      lines.push(line)
    }
  }

  for (const key of Object.keys(updates)) {
    lines.push(`${key}=${updates[key]}`)
  }

  fs.mkdirSync(path.dirname(BACKEND_ENV_PATH), { recursive: true })
  fs.writeFileSync(BACKEND_ENV_PATH, lines.join('\n') + (lines.length ? '\n' : ''), 'utf8')
}

app.post('/api/update-env', (req, res) => {
  const body = req.body || {}
  const googleClientId = (body.GOOGLE_CLIENT_ID || '').trim()
  const googleClientSecret = (body.GOOGLE_CLIENT_SECRET || '').trim()
  const googleRedirectUri = (body.GOOGLE_REDIRECT_URI || 'http://localhost:8000/auth/google/callback').trim()

  if (!googleClientId || !googleClientSecret) {
    return res.status(400).json({ success: false, error: 'GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are required.' })
  }

  try {
    updateEnvFile({
      GOOGLE_CLIENT_ID: googleClientId,
      GOOGLE_CLIENT_SECRET: googleClientSecret,
      GOOGLE_REDIRECT_URI: googleRedirectUri,
    })
    res.json({ success: true, displayPath: 'backend/.env' })
  } catch (err) {
    console.error('Failed to write .env:', err)
    res.status(500).json({ success: false, error: err.message })
  }
})

const url = `http://localhost:${PORT}`
app.listen(PORT, () => {
  console.log(`App Setup running at ${url}`)
  console.log(`Backend .env path: ${BACKEND_ENV_PATH}`)
  if (typeof openBrowser === 'function') {
    openBrowser(url).catch(() => console.log('Open the tool in your browser:', url))
  } else {
    console.log('Open the tool in your browser:', url)
  }
})
