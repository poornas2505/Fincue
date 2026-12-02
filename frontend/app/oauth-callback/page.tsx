'use client'

import { useEffect, useState, Suspense } from 'react'
import { useSearchParams, useRouter } from 'next/navigation'

function OAuthCallbackContent() {
  const searchParams = useSearchParams()
  const router = useRouter()
  const [status, setStatus] = useState<'processing' | 'success' | 'error'>('processing')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const handleOAuthCallback = async () => {
      try {
        // Plaid sends these params after OAuth:
        // - oauth_state_id: unique identifier for this OAuth flow
        // The parent window (PlaidLink component) handles the actual processing
        
        const oauthStateId = searchParams.get('oauth_state_id')
        
        if (!oauthStateId) {
          throw new Error('Missing OAuth state ID')
        }

        // Send message to parent window (Plaid Link handles the rest)
        if (window.opener) {
          window.opener.postMessage({
            type: 'plaid-oauth-callback',
            oauth_state_id: oauthStateId,
          }, window.location.origin)
          
          setStatus('success')
          
          // Close this window after a short delay
          setTimeout(() => {
            window.close()
            
            // Fallback: redirect to accounts page if window.close() fails
            setTimeout(() => {
              router.push('/accounts?oauth=success')
            }, 1000)
          }, 2000)
        } else {
          // No opener window, redirect to accounts
          router.push('/accounts?oauth=success')
        }
      } catch (err: any) {
        console.error('OAuth callback error:', err)
        setError(err.message || 'OAuth callback failed')
        setStatus('error')
      }
    }

    handleOAuthCallback()
  }, [searchParams, router])

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <div className="max-w-md w-full p-8 bg-white rounded-lg shadow-lg text-center">
        {status === 'processing' && (
          <>
            <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4"></div>
            <h2 className="text-xl font-semibold text-gray-900">
              Completing Connection...
            </h2>
            <p className="mt-2 text-sm text-gray-600">
              Please wait while we complete your bank connection.
            </p>
          </>
        )}

        {status === 'success' && (
          <>
            <div className="text-green-500 text-5xl mb-4">✓</div>
            <h2 className="text-xl font-semibold text-gray-900">
              Connection Successful!
            </h2>
            <p className="mt-2 text-sm text-gray-600">
              This window will close automatically...
            </p>
            <button
              onClick={() => router.push('/accounts')}
              className="mt-4 btn-primary"
            >
              Go to Accounts
            </button>
          </>
        )}

        {status === 'error' && (
          <>
            <div className="text-red-500 text-5xl mb-4">✗</div>
            <h2 className="text-xl font-semibold text-gray-900">
              Connection Failed
            </h2>
            <p className="mt-2 text-sm text-red-600">
              {error}
            </p>
            <button
              onClick={() => router.push('/accounts')}
              className="mt-4 btn-primary"
            >
              Return to Accounts
            </button>
          </>
        )}
      </div>
    </div>
  )
}

export default function OAuthCallback() {
  return (
    <Suspense fallback={
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="max-w-md w-full p-8 bg-white rounded-lg shadow-lg text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4"></div>
          <h2 className="text-xl font-semibold text-gray-900">Loading...</h2>
        </div>
      </div>
    }>
      <OAuthCallbackContent />
    </Suspense>
  )
}

