'use client'

import { useCallback, useState, useEffect } from 'react'
import { usePlaidLink } from 'react-plaid-link'
import { api } from '@/lib/api'
import { showToast } from '@/components/Toast'

interface PlaidLinkProps {
  onSuccess?: (result?: { itemId: string; staleAccounts: { id: string; mask?: string; name?: string }[] }) => void
  onExit?: () => void
  autoOpen?: boolean
  buttonText?: string
  onOpen?: () => void
  itemId?: string
}

export function PlaidLink({ onSuccess, onExit, autoOpen = true, buttonText = '+ Connect Account', onOpen, itemId }: PlaidLinkProps) {
  const [linkToken, setLinkToken] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const isReconnection = !!itemId

  const onPlaidSuccess = useCallback(
    async (publicToken: string, metadata: any) => {
      setLoading(true)
      try {
        if (isReconnection && itemId) {
          const refreshed = await api.refreshLinkedAccounts(itemId)
          onSuccess?.({
            itemId,
            staleAccounts: refreshed.stale_accounts || [],
          })
          await api.syncTransactions(itemId, 7)
        } else {
          await api.exchangePublicToken(publicToken, metadata)
          onSuccess?.()
        }
        showToast(
          isReconnection ? 'Reconnected! Data is refreshing.' : 'Account connected! Syncing transactions...',
          'success',
          3000
        )
      } catch (error: any) {
        console.error(isReconnection ? 'Reconnection sync failed:' : 'Exchange failed:', error)
        const errorMessage = error?.detail?.detail || error?.message || 'Something went wrong. Please try again.'
        showToast(errorMessage, 'error', 5000)
      } finally {
        setLoading(false)
      }
    },
    [onSuccess, isReconnection, itemId]
  )

  const config = {
    token: linkToken,
    onSuccess: onPlaidSuccess,
    onExit: onExit,
  }

  const { open, ready } = usePlaidLink(config)

  useEffect(() => {
    if (!isReconnection || linkToken || loading) return
    let cancelled = false
    setLoading(true)
    api.createLinkToken({ update_mode: true, item_id: itemId })
      .then((res) => {
        if (!cancelled) setLinkToken(res.link_token)
      })
      .catch((err) => {
        if (!cancelled) {
          console.error('Failed to create link token:', err)
          showToast(err?.detail?.detail ?? err?.message ?? 'Failed to start reconnection.', 'error', 5000)
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => { cancelled = true }
  }, [isReconnection, itemId])

  useEffect(() => {
    if (autoOpen && ready && linkToken) {
      open()
      onOpen?.()
    }
  }, [autoOpen, ready, linkToken, open, onOpen])

  const handleClick = async () => {
    if (!linkToken) {
      setLoading(true)
      try {
        const options = isReconnection && itemId
          ? { update_mode: true, item_id: itemId }
          : undefined
        const { link_token } = await api.createLinkToken(options)
        setLinkToken(link_token)
      } catch (error) {
        console.error('Failed to create link token:', error)
        showToast('Failed to initialize Plaid Link. Please try again.', 'error', 5000)
      } finally {
        setLoading(false)
      }
    } else {
      open()
    }
  }

  if (isReconnection) return null

  return (
    <button
      onClick={handleClick}
      disabled={loading || (linkToken !== null && !ready)}
      className="btn-primary"
    >
      {loading ? 'Loading...' : buttonText}
    </button>
  )
}
