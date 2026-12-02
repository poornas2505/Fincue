(function () {
  const API = '/api'

  const $ = (id) => document.getElementById(id)
  const envPath = $('envPath')
  const fileInput = $('fileInput')
  const fileStatus = $('fileStatus')
  const clientId = $('clientId')
  const clientSecret = $('clientSecret')
  const redirectUri = $('redirectUri')
  const saveBtn = $('saveBtn')
  const messageEl = $('message')

  const defaultRedirectUri = 'http://localhost:8000/auth/google/callback'

  // Tabs: switch panel and, for Upload JSON, open file picker immediately
  document.querySelectorAll('.tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach((t) => t.classList.remove('active'))
      document.querySelectorAll('.panel').forEach((p) => p.classList.remove('active'))
      tab.classList.add('active')
      $('panel-' + tab.dataset.tab).classList.add('active')
      if (tab.dataset.tab === 'upload') {
        setTimeout(() => fileInput.click(), 0)
      }
    })
  })

  // Load env path on load (generic path only)
  fetch(API + '/env-path')
    .then((r) => r.json())
    .then((data) => {
      envPath.textContent = 'Backend .env: ' + (data.displayPath || 'backend/.env') + (data.exists ? ' (file exists)' : ' (will be created)')
    })
    .catch(() => {
      envPath.textContent = 'Backend .env: backend/.env'
    })

  $('openFilePicker').addEventListener('click', () => fileInput.click())

  // File input: parse Google credentials JSON and fill form
  fileInput.addEventListener('change', (e) => {
    const file = e.target.files && e.target.files[0]
    fileStatus.textContent = ''
    fileStatus.classList.remove('error')
    if (!file) return

    const reader = new FileReader()
    reader.onload = () => {
      try {
        const json = JSON.parse(reader.result)
        // Google OAuth JSON can be { "web": { "client_id", "client_secret", "redirect_uris" } } or { "installed": { ... } }
        const web = json.web || json.installed || json
        const cid = web.client_id
        const secret = web.client_secret
        const uris = web.redirect_uris
        const firstUri = Array.isArray(uris) && uris.length ? uris[0] : defaultRedirectUri

        if (!cid || !secret) {
          fileStatus.textContent = 'JSON must contain client_id and client_secret (under "web" or "installed").'
          fileStatus.classList.add('error')
          return
        }
        clientId.value = cid
        clientSecret.value = secret
        redirectUri.value = firstUri || defaultRedirectUri
        fileStatus.textContent = 'Credentials loaded. You can click "Save to .env" or switch to "Enter manually" to edit.'
      } catch (err) {
        fileStatus.textContent = 'Invalid JSON: ' + err.message
        fileStatus.classList.add('error')
      }
    }
    reader.readAsText(file)
  })

  function showMessage(text, isError) {
    messageEl.textContent = text
    messageEl.className = 'message show ' + (isError ? 'error' : 'success')
  }

  saveBtn.addEventListener('click', () => {
    const cid = (clientId.value || '').trim()
    const secret = (clientSecret.value || '').trim()
    const uri = (redirectUri.value || '').trim() || defaultRedirectUri

    if (!cid || !secret) {
      showMessage('Please enter Client ID and Client secret (or upload the JSON file).', true)
      return
    }

    saveBtn.disabled = true
    fetch(API + '/update-env', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        GOOGLE_CLIENT_ID: cid,
        GOOGLE_CLIENT_SECRET: secret,
        GOOGLE_REDIRECT_URI: uri,
      }),
    })
      .then((r) => r.json())
      .then((data) => {
        if (data.success) {
          showMessage('Saved to ' + (data.displayPath || 'backend/.env') + '. Restart your backend for changes to take effect.', false)
        } else {
          showMessage(data.error || 'Failed to save.', true)
        }
      })
      .catch((err) => {
        showMessage('Request failed: ' + err.message, true)
      })
      .finally(() => {
        saveBtn.disabled = false
      })
  })
})()
