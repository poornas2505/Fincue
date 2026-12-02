/**
 * HTTPS entry for other computers on the home network.
 * The page is served from the Next.js dev server. Calls under /beewise-api
 * go to the FastAPI backend. This machine can keep using http://localhost:3000.
 */
const fs = require('fs')
const http = require('http')
const https = require('https')

const certDir = process.env.BEEWISE_CERT_DIR
const listenPort = Number(process.env.BEEWISE_HTTPS_PORT || 8443)
const frontendPort = Number(process.env.BEEWISE_FRONTEND_PORT || 3000)
const backendPort = Number(process.env.BEEWISE_BACKEND_PORT || 8002)
const apiPrefix = '/beewise-api'

function targetFor(url) {
  if (url === apiPrefix || url.startsWith(`${apiPrefix}/`) || url.startsWith(`${apiPrefix}?`)) {
    const path = url.slice(apiPrefix.length) || '/'
    return { port: backendPort, path }
  }
  return { port: frontendPort, path: url }
}

/**
 * Headers for the upstream request. X-Forwarded-For is set to the address the
 * connection really came from, replacing anything the caller sent. The backend
 * counts rate limits per address, so without this every computer on the
 * network would share one allowance, and a caller could pick its own address.
 */
function upstreamHeaders(req, target) {
  const address = (req.socket.remoteAddress || '').replace(/^::ffff:/, '')
  const headers = { ...req.headers, host: `127.0.0.1:${target.port}` }
  delete headers.forwarded
  delete headers['x-real-ip']
  // A caller on this machine needs no header: the backend already sees 127.0.0.1.
  if (address && address !== '127.0.0.1' && address !== '::1') {
    headers['x-forwarded-for'] = address
  } else {
    delete headers['x-forwarded-for']
  }
  return headers
}

function proxyRequest(req, res) {
  const target = targetFor(req.url || '/')
  const headers = upstreamHeaders(req, target)
  const upstream = http.request(
    {
      hostname: '127.0.0.1',
      port: target.port,
      path: target.path,
      method: req.method,
      headers,
    },
    (upstreamRes) => {
      res.writeHead(upstreamRes.statusCode || 502, upstreamRes.headers)
      upstreamRes.pipe(res)
    }
  )
  upstream.on('error', (error) => {
    if (!res.headersSent) {
      res.writeHead(502, { 'Content-Type': 'text/plain' })
    }
    res.end(`BeeWise proxy error: ${error.message}`)
  })
  req.pipe(upstream)
}

function proxyUpgrade(req, socket, head) {
  const target = targetFor(req.url || '/')
  const headers = upstreamHeaders(req, target)
  const upstream = http.request({
    hostname: '127.0.0.1',
    port: target.port,
    path: target.path,
    method: req.method,
    headers,
  })
  upstream.on('upgrade', (upstreamRes, upstreamSocket, upstreamHead) => {
    const lines = [`HTTP/1.1 ${upstreamRes.statusCode} ${upstreamRes.statusMessage || ''}`.trim()]
    for (const [key, value] of Object.entries(upstreamRes.headers)) {
      if (Array.isArray(value)) {
        value.forEach((item) => lines.push(`${key}: ${item}`))
      } else if (value !== undefined) {
        lines.push(`${key}: ${value}`)
      }
    }
    socket.write(`${lines.join('\r\n')}\r\n\r\n`)
    if (upstreamHead && upstreamHead.length) socket.write(upstreamHead)
    if (head && head.length) upstreamSocket.write(head)
    upstreamSocket.pipe(socket)
    socket.pipe(upstreamSocket)
    upstreamSocket.on('error', () => socket.destroy())
    socket.on('error', () => upstreamSocket.destroy())
  })
  upstream.on('error', () => socket.destroy())
  upstream.end()
}

const server = https.createServer(
  {
    key: fs.readFileSync(`${certDir}/server.key`),
    cert: fs.readFileSync(`${certDir}/server.crt`),
    ca: fs.readFileSync(`${certDir}/ca.crt`),
  },
  proxyRequest
)

server.on('upgrade', proxyUpgrade)
server.listen(listenPort, '0.0.0.0', () => {
  console.log(`BeeWise HTTPS proxy listening on 0.0.0.0:${listenPort}`)
})
