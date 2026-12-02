'use client'

import { Suspense, useEffect, useState } from 'react'
import { useSearchParams } from 'next/navigation'
import { OverviewDashboard, SyncAlert } from '@/components/OverviewDashboard'
import { LoginPrompt } from '@/components/LoginPrompt'
import { api } from '@/lib/api'

function HomeContent() {
  const searchParams = useSearchParams()
  const [overview, setOverview] = useState(null)
  const [alerts, setAlerts] = useState<SyncAlert[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [isAuthenticated, setIsAuthenticated] = useState(false)

  // Handle the return from Google sign-in: ?auth_code=... or ?auth_error=...
  // The code is single-use and is swapped for tokens with a POST, so no token is ever in the URL.
  // Use both searchParams and window.location so we never miss the callback on return from Google
  useEffect(() => {
    const params = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null
    const authCode = searchParams.get('auth_code') ?? params?.get('auth_code') ?? null
    const authError = searchParams.get('auth_error') ?? params?.get('auth_error') ?? null
    if (authCode) {
      // Take the code out of the address bar and history before using it.
      window.history.replaceState({}, '', window.location.pathname)
      setError(null)
      setLoading(true)
      api.exchangeGoogleCode(authCode)
        .then(() => {
          setIsAuthenticated(true)
          loadOverview()
        })
        .catch(() => {
          setError('Google sign-in failed. Please try again.')
          setIsAuthenticated(false)
          setLoading(false)
        })
      return
    }
    if (authError) {
      const messages: Record<string, string> = {
        access_denied: 'Google sign-in was cancelled.',
        invalid_token: 'Google sign-in failed. Please try again.',
        invalid_state: 'Google sign-in could not be confirmed for this browser. Please try again.',
        email_not_verified: 'Google has not verified this email address. Verify it with Google, then try again.',
      }
      setError(messages[authError] ?? 'Google sign-in failed. Please try again.')
      window.history.replaceState({}, '', window.location.pathname)
    }
  }, [searchParams])

  useEffect(() => {
    // Check if user has a token
    const checkAuth = () => {
      const token = api.getToken()
      if (token) {
        setIsAuthenticated(true)
        loadOverview()
      } else {
        setIsAuthenticated(false)
        setLoading(false)
      }
    }
    
    checkAuth()
    
    // Listen for storage changes (when token is cleared in another tab/window)
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'auth_token') {
        checkAuth()
      }
    }
    
    window.addEventListener('storage', handleStorageChange)
    
    return () => {
      window.removeEventListener('storage', handleStorageChange)
    }
  }, [])

  useEffect(() => {
    if (!isAuthenticated || !alerts.some((alert) => alert.review_state === 'held')) return
    const timer = window.setInterval(() => { loadOverview() }, 5000)
    return () => window.clearInterval(timer)
  }, [isAuthenticated, alerts])

  const loadOverview = async () => {
    try {
      const [data, accounts] = await Promise.all([
        api.getOverview(),
        api.getAccounts().catch(() => []),
      ])
      setOverview(data)
      setAlerts(
        (accounts || []).filter(
          (account: SyncAlert) =>
            account.review_state === 'missing' ||
            account.review_state === 'held' ||
            account.review_state === 'replacement' ||
            account.needs_relink
        )
      )
    } catch (err: any) {
      // If unauthorized, clear token and show login
      if (err.message.includes('401') || err.message.includes('authenticated')) {
        api.clearToken()
        setIsAuthenticated(false)
      } else {
        setError(err.message || 'Failed to load overview')
      }
    } finally {
      setLoading(false)
    }
  }

  const handleLoginSuccess = () => {
    setIsAuthenticated(true)
    setLoading(true)
    loadOverview()
  }

  if (!isAuthenticated) {
    return <LoginPrompt onLoginSuccess={handleLoginSuccess} authError={error} />
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="text-gray-600">Loading...</div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="card bg-red-50 border border-red-200">
        <p className="text-red-800">{error}</p>
        <button 
          onClick={() => { api.logout().finally(() => setIsAuthenticated(false)) }}
          className="mt-4 text-sm text-red-600 hover:text-red-800"
        >
          Sign out and try again
        </button>
      </div>
    )
  }

  return (
    <div>
      <div className="sticky top-28 md:top-16 z-10 -mx-0 border-b border-gray-200 bg-gray-50 pb-4 pt-0 mb-6">
        <h1 className="text-2xl font-bold md:text-3xl">Overview</h1>
      </div>
      {overview && <OverviewDashboard data={overview} alerts={alerts} />}
    </div>
  )
}

// useSearchParams needs a Suspense boundary for the production build.
export default function Home() {
  return (
    <Suspense fallback={null}>
      <HomeContent />
    </Suspense>
  )
}
