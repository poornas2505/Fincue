'use client'

import { Suspense, useEffect, useState } from 'react'
import { useSearchParams, useRouter } from 'next/navigation'
import { api } from '@/lib/api'

function AcceptInvitationPageContent() {
  const searchParams = useSearchParams()
  const router = useRouter()
  const [code, setCode] = useState('')
  const [token, setToken] = useState<string | null>(null)
  const [accepting, setAccepting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)

  useEffect(() => {
    // Check if token is in URL
    const urlToken = searchParams.get('token')
    if (urlToken) {
      setToken(urlToken)
    }
  }, [searchParams])

  const handleAccept = async () => {
    if (!code.trim() && !token) {
      setError('Please enter the invitation code or use the invitation link')
      return
    }

    setAccepting(true)
    setError(null)

    try {
      await api.acceptInvitation(code.trim() || undefined, token || undefined)
      setSuccess(true)
      setTimeout(() => {
        router.push('/profile')
      }, 2000)
    } catch (err: any) {
      setError(err.message || 'Failed to accept invitation')
    } finally {
      setAccepting(false)
    }
  }

  if (success) {
    return (
      <div className="container mx-auto px-4 py-16">
        <div className="max-w-md mx-auto card text-center">
          <div className="mb-6">
            <div className="w-16 h-16 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <svg className="w-8 h-8 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
              </svg>
            </div>
            <h1 className="text-2xl font-bold text-gray-900 mb-2">Invitation Accepted!</h1>
            <p className="text-gray-600">You've successfully accepted the collaboration invitation.</p>
            <p className="text-sm text-gray-500 mt-2">Redirecting to your profile...</p>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="container mx-auto px-4 py-16">
      <div className="max-w-md mx-auto card">
        <h1 className="text-2xl font-bold mb-6">Accept Collaboration Invitation</h1>

        {error && (
          <div className="mb-4 p-4 bg-red-50 border border-red-200 rounded-lg">
            <p className="text-red-800 text-sm">{error}</p>
          </div>
        )}

        {token ? (
          <div className="mb-6 p-4 bg-blue-50 border border-blue-200 rounded-lg">
            <p className="text-sm text-blue-800">
              You've been invited via invitation link. Click the button below to accept.
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Invitation Code
              </label>
              <input
                type="text"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                placeholder="Enter 6-digit code"
                className="w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 text-center text-2xl tracking-widest"
                maxLength={6}
                autoFocus
              />
              <p className="text-xs text-gray-500 mt-2">
                Enter the 6-digit code from your invitation email (valid for 5 minutes)
              </p>
            </div>
          </div>
        )}

        <button
          onClick={handleAccept}
          disabled={accepting || (!code.trim() && !token)}
          className="w-full px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
        >
          {accepting ? 'Accepting...' : 'Accept Invitation'}
        </button>

        <p className="mt-6 text-sm text-gray-600 text-center">
          Don't have an account? <a href="/" className="text-blue-600 hover:underline">Sign up here</a>
        </p>
      </div>
    </div>
  )
}

// useSearchParams needs a Suspense boundary for the production build.
export default function AcceptInvitationPage() {
  return (
    <Suspense fallback={null}>
      <AcceptInvitationPageContent />
    </Suspense>
  )
}
