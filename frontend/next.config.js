/** @type {import('next').NextConfig} */

const isDev = process.env.NODE_ENV !== 'production'

/** Origin of the configured API, so the browser may call it. */
function apiOrigin() {
  try {
    return new URL(process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').origin
  } catch {
    return 'http://localhost:8000'
  }
}

/**
 * Content-Security-Policy for every page.
 * - Scripts: this site only and Plaid Link. Next.js needs inline scripts, and its
 *   dev server needs eval for hot reload, so eval is allowed in dev only.
 * - Connections: this site, the API and Plaid.
 * - frame-ancestors 'none': the app can never be shown inside another page.
 */
/** Extra API address set by ./start.sh when the app is shared over plain HTTP. */
function sharedApiOrigins() {
  return (process.env.BEEWISE_CSP_CONNECT || '')
    .split(',')
    .map((value) => {
      try {
        const url = new URL(value.trim())
        return ['http:', 'https:'].includes(url.protocol) ? url.origin : null
      } catch {
        return null
      }
    })
    .filter(Boolean)
}

function contentSecurityPolicy() {
  const scriptSrc = ["'self'", "'unsafe-inline'", 'https://cdn.plaid.com']
  const connectSrc = [
    "'self'",
    apiOrigin(),
    'http://localhost:*',
    'http://127.0.0.1:*',
    'https://*.plaid.com',
  ]
  connectSrc.push(...sharedApiOrigins())
  if (isDev) {
    scriptSrc.push("'unsafe-eval'")
    connectSrc.push('ws:', 'wss:')
  }
  return [
    "default-src 'self'",
    `script-src ${scriptSrc.join(' ')}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    `connect-src ${connectSrc.join(' ')}`,
    "frame-src https://cdn.plaid.com",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join('; ')
}

const securityHeaders = [
  { key: 'Content-Security-Policy', value: contentSecurityPolicy() },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'no-referrer' },
  // For browsers that do not support frame-ancestors.
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
]

const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  env: {
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000',
  },
  async headers() {
    return [{ source: '/:path*', headers: securityHeaders }]
  },
}

module.exports = nextConfig
