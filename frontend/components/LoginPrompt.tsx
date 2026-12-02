'use client'

import { useEffect, useState } from 'react'
import { api } from '@/lib/api'

interface LoginPromptProps {
  onLoginSuccess: () => void
  authError?: string | null
}

export function LoginPrompt({ onLoginSuccess, authError }: LoginPromptProps) {
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [mode, setMode] = useState<'signin' | 'signup'>('signin')
  const isSignup = mode === 'signup'
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const displayError = error || authError || null

  // A sign-up waiting for its emailed link. emailSent is false when the server
  // has no email settings and wrote the link to its log instead.
  const [pending, setPending] = useState<{ emailSent: boolean } | null>(null)
  const [resendState, setResendState] = useState<'idle' | 'sending' | 'sent'>('idle')
  // The token from an emailed link (/#verify=...), waiting for the password.
  const [verifyToken, setVerifyToken] = useState<string | null>(null)

  useEffect(() => {
    const match = window.location.hash.match(/^#verify=(.+)$/)
    if (!match) return
    let token = match[1]
    try {
      token = decodeURIComponent(token)
    } catch {
      // Not valid encoding. The server will refuse it with a clear message.
    }
    setVerifyToken(token)
    // Take the token out of the address bar and history before using it.
    window.history.replaceState({}, '', window.location.pathname + window.location.search)
  }, [])

  const backToSignIn = () => {
    setPending(null)
    setVerifyToken(null)
    setResendState('idle')
    setMode('signin')
    setPassword('')
    setError(null)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    setError(null)

    try {
      if (isSignup) {
        const result = await api.register(email, password, name || email.split('@')[0])
        setResendState('idle')
        setPending({ emailSent: result.email_sent })
        return
      }
      await api.login(email, password)
      onLoginSuccess()
    } catch (err: any) {
      if (!isSignup && err.status === 403) {
        // Right password, but the emailed link has not been confirmed yet.
        setResendState('idle')
        setPending({ emailSent: true })
      } else {
        setError(err.message || 'Login failed')
      }
    } finally {
      setLoading(false)
    }
  }

  const handleResend = async () => {
    setError(null)
    setResendState('sending')
    try {
      await api.resendVerification(email, password)
      setResendState('sent')
    } catch (err: any) {
      setResendState('idle')
      setError(err.message || 'Could not send the email. Please try again.')
    }
  }

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!verifyToken) return
    setLoading(true)
    setError(null)
    try {
      await api.verifyEmail(verifyToken, password)
      setVerifyToken(null)
      onLoginSuccess()
    } catch (err: any) {
      setError(err.message || 'Could not confirm your email. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  const [googleLoading, setGoogleLoading] = useState(false)

  const handleGoogleClick = async () => {
    setError(null)
    setGoogleLoading(true)
    try {
      const { configured } = await api.getGoogleOAuthStatus()
      if (configured) {
        // Redirect immediately so user sees Google's page
        window.location.href = api.getGoogleAuthUrl()
        return
      } else {
        setError('Google sign-in is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env (or use the App Setup tool: run app_setup and add your Google OAuth credentials).')
      }
    } catch (_) {
      setError('Could not reach the backend. Is it running? Start it and try again, or sign in with email.')
    } finally {
      setGoogleLoading(false)
    }
  }

  const errorBox = displayError && (
    <div className="rounded-md bg-red-50 p-4">
      <p className="text-sm text-red-800">{displayError}</p>
    </div>
  )
  const inputClass = "mt-1 appearance-none relative block w-full px-3 py-2 border border-gray-300 rounded-md placeholder-gray-500 text-gray-900 focus:outline-none focus:ring-primary focus:border-primary sm:text-sm"
  const primaryButtonClass = "group relative w-full flex justify-center py-2 px-4 border border-transparent text-sm font-medium rounded-md text-white bg-primary hover:bg-primary-dark focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"

  if (verifyToken) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="max-w-md w-full space-y-6 p-8 bg-white rounded-lg shadow-lg">
          <div>
            <h2 className="text-3xl font-bold text-center text-gray-900">🐝 Confirm your email</h2>
            <p className="mt-2 text-center text-sm text-gray-600">
              Enter the password you chose when you signed up to finish creating your account.
            </p>
          </div>
          <form className="space-y-6" onSubmit={handleVerify}>
            <div>
              <label htmlFor="verify-password" className="block text-sm font-medium text-gray-700">
                Password
              </label>
              <input
                id="verify-password"
                name="password"
                type="password"
                required
                maxLength={128}
                autoComplete="current-password"
                autoFocus
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={inputClass}
                placeholder="Your password"
              />
            </div>
            {errorBox}
            <button type="submit" disabled={loading} className={primaryButtonClass}>
              {loading ? 'Confirming...' : 'Confirm and sign in'}
            </button>
            <p className="text-xs text-center text-gray-500">
              Did not sign up for BeeWise? Close this page. No account is created unless the password matches.
            </p>
            <p className="text-sm text-center text-gray-600">
              <button type="button" onClick={backToSignIn} className="font-medium text-primary hover:underline">
                Back to sign in
              </button>
            </p>
          </form>
        </div>
      </div>
    )
  }

  if (pending) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="max-w-md w-full space-y-6 p-8 bg-white rounded-lg shadow-lg">
          <div>
            <h2 className="text-3xl font-bold text-center text-gray-900">🐝 Check your email</h2>
            {pending.emailSent ? (
              <p className="mt-2 text-center text-sm text-gray-600">
                We sent a link to <strong>{email}</strong>. Open it and enter your password to finish creating your account. The link is valid for 24 hours.
              </p>
            ) : (
              <p className="mt-2 text-center text-sm text-gray-600">
                This server has no email settings, so the confirmation link for <strong>{email}</strong> was written to the backend log instead. Open that link to finish creating your account.
              </p>
            )}
          </div>
          {errorBox}
          {resendState === 'sent' && (
            <div className="rounded-md bg-green-50 p-4">
              <p className="text-sm text-green-800">A new link is on its way. Earlier links no longer work.</p>
            </div>
          )}
          <button
            type="button"
            onClick={handleResend}
            disabled={resendState === 'sending'}
            className="w-full flex justify-center py-2 px-4 border border-gray-300 rounded-md text-sm font-medium text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {resendState === 'sending' ? 'Sending...' : 'Send a new link'}
          </button>
          <p className="text-sm text-center text-gray-600">
            <button type="button" onClick={backToSignIn} className="font-medium text-primary hover:underline">
              Back to sign in
            </button>
          </p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <div className="max-w-md w-full space-y-8 p-8 bg-white rounded-lg shadow-lg">
        <div>
          <h2 className="text-3xl font-bold text-center text-gray-900">
            🐝 Welcome to BeeWise
          </h2>
          <p className="mt-2 text-center text-sm text-gray-600">
            {isSignup ? 'Create an account to manage your finances' : 'Sign in to manage your finances'}
          </p>
        </div>
        <form className="mt-8 space-y-6" onSubmit={handleSubmit}>
          <div className="space-y-4">
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-gray-700">
                Email address
              </label>
              <input
                id="email"
                name="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 appearance-none relative block w-full px-3 py-2 border border-gray-300 rounded-md placeholder-gray-500 text-gray-900 focus:outline-none focus:ring-primary focus:border-primary sm:text-sm"
                placeholder="you@example.com"
              />
            </div>
            <div>
              <label htmlFor="password" className="block text-sm font-medium text-gray-700">
                Password
              </label>
              <input
                id="password"
                name="password"
                type="password"
                required
                minLength={isSignup ? 8 : undefined}
                maxLength={128}
                autoComplete={isSignup ? 'new-password' : 'current-password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 appearance-none relative block w-full px-3 py-2 border border-gray-300 rounded-md placeholder-gray-500 text-gray-900 focus:outline-none focus:ring-primary focus:border-primary sm:text-sm"
                placeholder={isSignup ? 'At least 8 characters' : 'Your password'}
              />
            </div>
            {isSignup && (
              <div>
                <label htmlFor="name" className="block text-sm font-medium text-gray-700">
                  Name (optional)
                </label>
                <input
                  id="name"
                  name="name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-1 appearance-none relative block w-full px-3 py-2 border border-gray-300 rounded-md placeholder-gray-500 text-gray-900 focus:outline-none focus:ring-primary focus:border-primary sm:text-sm"
                  placeholder="Your Name"
                />
              </div>
            )}
          </div>

          {displayError && (
            <div className="rounded-md bg-red-50 p-4">
              <p className="text-sm text-red-800">{displayError}</p>
            </div>
          )}

          <div>
            <button
              type="submit"
              disabled={loading}
              className="group relative w-full flex justify-center py-2 px-4 border border-transparent text-sm font-medium rounded-md text-white bg-primary hover:bg-primary-dark focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {loading
                ? (isSignup ? 'Creating account...' : 'Signing in...')
                : (isSignup ? 'Create Account' : 'Sign In')}
            </button>
          </div>

          <p className="text-sm text-center text-gray-600">
            {isSignup ? 'Already have an account?' : 'New to BeeWise?'}{' '}
            <button
              type="button"
              onClick={() => {
                setMode(isSignup ? 'signin' : 'signup')
                setError(null)
              }}
              className="font-medium text-primary hover:underline"
            >
              {isSignup ? 'Sign in' : 'Create an account'}
            </button>
          </p>

          <div className="relative my-6">
            <div className="absolute inset-0 flex items-center">
              <div className="w-full border-t border-gray-200" />
            </div>
            <div className="relative flex justify-center text-sm">
              <span className="px-2 bg-white text-gray-500">Or</span>
            </div>
          </div>

          <div className="space-y-3">
            <p className="text-xs text-gray-600">
              By continuing with Google, you grant BeeWise access to your <strong>email and profile</strong> to sign you in. Google will show the exact permissions on the next screen before you approve.
            </p>
            <button
              type="button"
              onClick={handleGoogleClick}
              disabled={googleLoading}
              className="w-full flex items-center justify-center gap-2 py-2 px-4 border border-gray-300 rounded-md text-sm font-medium text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <svg className="w-5 h-5" viewBox="0 0 24 24">
                <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
                <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
                <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
                <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
              </svg>
              {googleLoading ? 'Redirecting to Google…' : 'Continue with Google'}
            </button>
          </div>

        </form>
      </div>
    </div>
  )
}

