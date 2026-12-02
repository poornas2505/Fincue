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
// This tool writes secrets to backend/.env, so it only listens on this computer.
const HOST = '127.0.0.1'
const LOCAL_HOSTNAMES = new Set(['localhost', '127.0.0.1', '[::1]'])

/** True when a Host header or an Origin points at this computer on our port. */
function isLocalAuthority(value, { isOrigin }) {
  try {
    const parsed = new URL(isOrigin ? value : `http://${value}`)
    if (isOrigin && parsed.protocol !== 'http:') return false
    const port = parsed.port || '80'
    return LOCAL_HOSTNAMES.has(parsed.hostname) && port === String(PORT)
  } catch (_) {
    return false
  }
}

/** Only an http(s) URL with no line breaks or spaces may be written as the redirect URI. */
function isValidRedirectUri(value) {
  if (/\s/.test(value)) return false
  try {
    const parsed = new URL(value)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch (_) {
    return false
  }
}

// Resolve path to backend .env (repo root is parent of app_setup)
const BACKEND_ENV_PATH = path.resolve(__dirname, '..', 'backend', '.env')

// Refuse requests that reach this server under another name (DNS rebinding)
// or that another website's page tries to send from the browser.
app.use((req, res, next) => {
  const host = req.headers.host
  const origin = req.headers.origin
  if (!host || !isLocalAuthority(host, { isOrigin: false })) {
    return res.status(403).json({ success: false, error: 'Open this tool at http://localhost:' + PORT })
  }
  if (origin && !isLocalAuthority(origin, { isOrigin: true })) {
    return res.status(403).json({ success: false, error: 'Requests from other sites are not allowed.' })
  }
  next()
})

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
  for (const [key, value] of Object.entries(updates)) {
    // A line break in a value would add extra variables to the file.
    if (typeof value !== 'string' || /[\r\n\0]/.test(value)) {
      throw new Error(`${key} must be a single line of text.`)
    }
  }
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
  const fields = ['GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'GOOGLE_REDIRECT_URI']
  for (const field of fields) {
    const value = body[field]
    if (value !== undefined && value !== null && typeof value !== 'string') {
      return res.status(400).json({ success: false, error: `${field} must be text.` })
    }
  }
  const googleClientId = (body.GOOGLE_CLIENT_ID || '').trim()
  const googleClientSecret = (body.GOOGLE_CLIENT_SECRET || '').trim()
  const googleRedirectUri = (body.GOOGLE_REDIRECT_URI || 'http://localhost:8000/auth/google/callback').trim()

  if (!googleClientId || !googleClientSecret) {
    return res.status(400).json({ success: false, error: 'GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are required.' })
  }
  // Checked after trim, so a trailing newline from a paste is fine but one inside a value is not.
  if (/[\r\n\0]/.test(googleClientId) || /[\r\n\0]/.test(googleClientSecret)) {
    return res.status(400).json({ success: false, error: 'Client ID and client secret must each be a single line.' })
  }
  if (!isValidRedirectUri(googleRedirectUri)) {
    return res.status(400).json({ success: false, error: 'GOOGLE_REDIRECT_URI must be an http or https URL.' })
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
app.listen(PORT, HOST, () => {
  console.log(`App Setup running at ${url}`)
  console.log(`Backend .env path: ${BACKEND_ENV_PATH}`)
  if (typeof openBrowser === 'function') {
    openBrowser(url).catch(() => console.log('Open the tool in your browser:', url))
  } else {
    console.log('Open the tool in your browser:', url)
  }
})
