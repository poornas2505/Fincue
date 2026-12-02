'use client'

import { Suspense, useEffect, useState } from 'react'
import { useSearchParams } from 'next/navigation'
import { api } from '@/lib/api'
import { formatCurrency, formatDate, formatDateTime } from '@/lib/utils'
import { PlaidLink } from '@/components/PlaidLink'
import { InstitutionLogo } from '@/components/InstitutionLogo'
import { StaleAccountPrompt } from '@/components/StaleAccountPrompt'

function AccountsPageContent() {
  const searchParams = useSearchParams()
  const fixAccountId = searchParams.get('fix')
  const [accounts, setAccounts] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [expandedAccount, setExpandedAccount] = useState<string | null>(null)
  const [accountTransactions, setAccountTransactions] = useState<{ [key: string]: any[] }>({})
  const [loadingTransactions, setLoadingTransactions] = useState<{ [key: string]: boolean }>({})
  const [editingHolderName, setEditingHolderName] = useState<string | null>(null)
  const [holderNameValue, setHolderNameValue] = useState<string>('')
  const [availableNames, setAvailableNames] = useState<{ [key: string]: any[] }>({})
  const [loadingNames, setLoadingNames] = useState<{ [key: string]: boolean }>({})
  const [reconnectingItemId, setReconnectingItemId] = useState<string | null>(null)
  const [staleFocus, setStaleFocus] = useState<{ itemId: string; nonce: number } | null>(null)

  useEffect(() => {
    loadAccounts()
  }, [])

  useEffect(() => {
    if (!fixAccountId || accounts.length === 0) return
    const card = document.getElementById(`account-${fixAccountId}`)
    card?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [fixAccountId, accounts])

  useEffect(() => {
    if (!staleFocus) return
    const stillStale = accounts.some(
      (account) => account.item_id === staleFocus.itemId && account.review_state === 'missing'
    )
    if (!stillStale) setStaleFocus(null)
  }, [accounts, staleFocus])

  useEffect(() => {
    if (!accounts.some((account) => account.review_state === 'held')) return
    const timer = window.setInterval(() => { loadAccounts() }, 5000)
    return () => window.clearInterval(timer)
  }, [accounts])

  const loadAccounts = async () => {
    try {
      const data = await api.getAccounts()
      setAccounts(data)
      return data
    } catch (error) {
      console.error('Failed to load accounts:', error)
      return []
    } finally {
      setLoading(false)
    }
  }

  const handleLinkSuccess = () => {
    loadAccounts()
  }

  const handleRemoveItem = async (itemId: string, institutionName: string) => {
    if (!confirm(`Are you sure you want to disconnect all accounts from ${institutionName}?`)) {
      return
    }

    try {
      await api.removeItem(itemId)
      alert('Bank connection removed successfully!')
      loadAccounts()
    } catch (error: any) {
      console.error('Remove failed:', error)
      alert('Failed to remove bank connection: ' + (error.message || 'Unknown error'))
    }
  }

  const handleReconnect = (itemId: string) => {
    if (reconnectingItemId) return
    setReconnectingItemId(itemId)
  }

  const handleReconnectSuccess = async (result?: { itemId: string; staleAccounts: { id: string }[] }) => {
    setReconnectingItemId(null)
    await loadAccounts()
    if (result?.itemId && result.staleAccounts?.length) {
      setStaleFocus({ itemId: result.itemId, nonce: Date.now() })
    }
  }

  const handleReconnectExit = () => {
    setReconnectingItemId(null)
  }

  const loadAccountTransactions = async (accountId: string) => {
    if (accountTransactions[accountId]) {
      // Already loaded, just toggle
      setExpandedAccount(expandedAccount === accountId ? null : accountId)
      return
    }

    setLoadingTransactions({ ...loadingTransactions, [accountId]: true })
    try {
      // Fetch transactions for this account (we'll need to add a filter param)
      const allTransactions = await api.getTransactions({ limit: 100 })
      // Filter by account on frontend for now
      const filtered = allTransactions.filter((t: any) => t.account_pk === accountId)
      setAccountTransactions({ ...accountTransactions, [accountId]: filtered })
      setExpandedAccount(accountId)
    } catch (error) {
      console.error('Failed to load transactions:', error)
      alert('Failed to load transactions')
    } finally {
      setLoadingTransactions({ ...loadingTransactions, [accountId]: false })
    }
  }

  const loadAvailableNames = async (accountId: string) => {
    if (availableNames[accountId]) {
      return // Already loaded
    }

    setLoadingNames({ ...loadingNames, [accountId]: true })
    try {
      const names = await api.getAvailableAccountHolderNames(accountId)
      setAvailableNames({ ...availableNames, [accountId]: names })
    } catch (error) {
      console.error('Failed to load available names:', error)
    } finally {
      setLoadingNames({ ...loadingNames, [accountId]: false })
    }
  }

  const handleEditHolderName = async (account: any) => {
    await loadAvailableNames(account.id)
    setEditingHolderName(account.id)
    setHolderNameValue(account.account_holder_name || '')
  }

  const handleSaveHolderName = async (accountId: string) => {
    try {
      await api.updateAccountHolderName(accountId, holderNameValue)
      // Update local state
      setAccounts(accounts.map(acc => 
        acc.id === accountId 
          ? { ...acc, account_holder_name: holderNameValue }
          : acc
      ))
      setEditingHolderName(null)
      setHolderNameValue('')
    } catch (error: any) {
      console.error('Failed to update holder name:', error)
      alert('Failed to update account holder name: ' + (error.message || 'Unknown error'))
    }
  }

  const handleCancelEditHolderName = () => {
    setEditingHolderName(null)
    setHolderNameValue('')
  }

  if (loading) {
    return <div>Loading...</div>
  }

  // Group accounts by item_id
  const accountsByItem = accounts.reduce((acc, account) => {
    if (!acc[account.item_id]) {
      acc[account.item_id] = []
    }
    acc[account.item_id].push(account)
    return acc
  }, {} as Record<string, any[]>)

  return (
    <div className="flex gap-6">
      {/* Left side - Accounts */}
      <div className="flex-1">
        <div className="sticky top-28 md:top-16 z-10 mb-6 flex items-center justify-between border-b border-gray-200 bg-gray-50 pb-4 pt-0">
          <h1 className="text-2xl font-bold md:text-3xl">Accounts</h1>
          <PlaidLink onSuccess={handleLinkSuccess} />
        </div>

        {reconnectingItemId && (
          <PlaidLink
            onSuccess={handleReconnectSuccess}
            onExit={handleReconnectExit}
            itemId={reconnectingItemId}
          />
        )}

        <div className="space-y-6">
        {Object.entries(accountsByItem).map(([itemId, itemAccounts]) => {
          const firstAccount = (itemAccounts as any[])[0]
          const institutionName = firstAccount.institution_name || firstAccount.institution_id || 'Unknown Institution'
          const needsRelink = firstAccount.needs_relink || (itemAccounts as any[]).some((acc: any) => acc.needs_relink)
          const replacementLocked = (itemAccounts as any[]).some((acc: any) =>
            acc.review_state === 'held' || acc.review_state === 'replacement'
          )
          
          // Debug: log account data
          // console.log('Account data:', { institution_id: firstAccount.institution_id, institution_name: firstAccount.institution_name, institution_logo: firstAccount.institution_logo ? 'present' : 'missing' })
          
          return (
            <div key={itemId} className="card">
              {/* Bank Header */}
              <div className="mb-4 flex flex-col gap-3 border-b border-gray-200 pb-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-center gap-3">
                  <InstitutionLogo 
                    institutionLogo={firstAccount.institution_logo}
                    institutionId={firstAccount.institution_id}
                    institutionName={institutionName}
                  />
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <h2 className="text-xl font-bold">{institutionName}</h2>
                      {needsRelink && (
                        <span className="bg-yellow-100 text-yellow-800 px-2 py-1 rounded-full text-xs font-medium flex items-center gap-1">
                          ⚠️ Needs Reconnection
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-gray-600">{(itemAccounts as any[]).length} account(s)</p>
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => handleReconnect(itemId)}
                    disabled={reconnectingItemId === itemId || replacementLocked}
                    className="text-blue-600 hover:text-blue-700 text-sm font-medium px-3 py-2 disabled:opacity-50"
                  >
                    {reconnectingItemId === itemId ? 'Connecting...' : '🔄 Reconnect'}
                  </button>
                  <button
                    onClick={() => handleRemoveItem(itemId, institutionName)}
                    disabled={replacementLocked}
                    className="text-red-600 hover:text-red-700 text-sm font-medium px-3 py-2 disabled:opacity-50"
                  >
                    🗑️ Remove
                  </button>
                </div>
              </div>
              
              {needsRelink && (
                <div className="mb-4 p-4 bg-yellow-50 border border-yellow-200 rounded-lg">
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex-1">
                      <p className="text-sm text-yellow-800 font-medium mb-2">
                        ⚠️ Action Required: Account needs reconnection
                      </p>
                      <p className="text-sm text-yellow-700">
                        This account connection needs to be refreshed to continue syncing. 
                        Click "Reconnect" to securely re-add it.
                      </p>
                    </div>
                    <button
                      onClick={() => handleReconnect(itemId)}
                      disabled={reconnectingItemId === itemId}
                      className="bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium px-4 py-2 rounded whitespace-nowrap disabled:opacity-50"
                    >
                      {reconnectingItemId === itemId ? 'Connecting...' : '🔄 Reconnect Now'}
                    </button>
                  </div>
                </div>
              )}

              {/* Accounts List */}
              <div className="space-y-3">
                {(itemAccounts as any[]).map((account) => (
                  <div 
                    key={account.id}
                    id={`account-${account.id}`}
                    className={`py-3 px-3 rounded transition-colors ${
                      fixAccountId === account.id
                        ? 'bg-amber-50 border-2 border-amber-300'
                        : expandedAccount === account.id
                          ? 'bg-blue-50 border-2 border-blue-300'
                          : 'hover:bg-gray-50'
                    }`}
                  >
                    <div 
                      className="flex cursor-pointer flex-col gap-3 sm:flex-row sm:items-start sm:justify-between"
                      onClick={() => loadAccountTransactions(account.id)}
                    >
                      <div className="flex min-w-0 items-start gap-3 flex-1">
                        <InstitutionLogo 
                          institutionLogo={account.institution_logo}
                          institutionId={account.institution_id}
                          institutionName={account.institution_name || institutionName}
                        />
                        <div className="min-w-0 flex-1">
                          <h3 className="font-semibold break-words">
                            {account.name}
                            {account.mask && ` (...${account.mask})`}
                          </h3>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5">
                            {account.review_state === 'inactive' && (
                              <span className="rounded-full bg-gray-200 px-2 py-0.5 text-xs font-medium text-gray-700">Inactive</span>
                            )}
                            {account.review_state === 'missing' && (
                              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">Not updating</span>
                            )}
                            {(account.review_state === 'held' || account.review_state === 'replacement') && (
                              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">Locked</span>
                            )}
                            <span className="text-xs text-gray-500">{account.institution_name || institutionName}</span>
                          </div>
                          <p className="text-sm text-gray-600">
                            {account.type} • {account.subtype}
                          </p>
                          {/* Account Holder Name */}
                          <div className="mt-2 flex flex-wrap items-center gap-2">
                            <span className="text-xs text-gray-500">Holder:</span>
                            {editingHolderName === account.id ? (
                              <div className="flex items-center gap-2">
                                {loadingNames[account.id] ? (
                                  <span className="text-xs text-gray-500">Loading...</span>
                                ) : (
                                  <>
                                    <select
                                      value={holderNameValue}
                                      onChange={(e) => setHolderNameValue(e.target.value)}
                                      onClick={(e) => e.stopPropagation()}
                                      className="text-xs px-2 py-1 border rounded focus:outline-none focus:ring-1 focus:ring-blue-500"
                                    >
                                      {availableNames[account.id]?.map((nameOption: any, idx: number) => (
                                        <option key={idx} value={nameOption.name}>
                                          {nameOption.name}
                                          {nameOption.relationship_type ? ` (${nameOption.relationship_type})` : ''}
                                        </option>
                                      ))}
                                    </select>
                                    <button
                                      onClick={(e) => {
                                        e.stopPropagation()
                                        handleSaveHolderName(account.id)
                                      }}
                                      className="text-xs px-2 py-1 bg-blue-600 text-white rounded hover:bg-blue-700"
                                    >
                                      Save
                                    </button>
                                    <button
                                      onClick={(e) => {
                                        e.stopPropagation()
                                        handleCancelEditHolderName()
                                      }}
                                      className="text-xs px-2 py-1 bg-gray-200 text-gray-700 rounded hover:bg-gray-300"
                                    >
                                      Cancel
                                    </button>
                                  </>
                                )}
                              </div>
                            ) : (
                              <div className="flex items-center gap-2">
                                <span className="text-xs text-gray-700 font-medium">
                                  {account.account_holder_name || 'Not set'}
                                </span>
                                {(account.is_owner || account.can_edit) && account.review_state !== 'held' && account.review_state !== 'replacement' && (
                                  <button
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      handleEditHolderName(account)
                                    }}
                                    className="shrink-0 whitespace-nowrap rounded px-2 py-1 text-xs text-blue-600 hover:bg-blue-50 hover:text-blue-800"
                                    title={account.is_owner ? 'Edit account holder name' : 'Edit account holder name (Editor access)'}
                                  >
                                    ✏️ Edit
                                  </button>
                                )}
                              </div>
                            )}
                          </div>
                        </div>
                      </div>
                      <div className="shrink-0 text-left sm:text-right">
                        <p className="text-xl font-bold">
                          {formatCurrency(account.current_balance || 0)}
                        </p>
                        {account.available_balance !== null && account.type === 'depository' && (
                          <p className="text-sm text-gray-600">
                            Available: {formatCurrency(account.available_balance)}
                          </p>
                        )}
                        <p className="text-xs text-gray-500 mt-1">
                          {account.last_sync_at
                            ? `Last synced ${formatDateTime(account.last_sync_at)}`
                            : 'Not synced yet'}
                        </p>
                        {/* Payment info for credit cards and loans (from Plaid Liabilities) */}
                        {(account.type === 'credit' || account.type === 'loan') && (
                          <div className="mt-2 space-y-0.5 text-left text-sm text-gray-600 sm:text-right">
                            {account.statement_balance != null && (
                              <p>Statement balance: <span className="font-medium text-gray-800">{formatCurrency(account.statement_balance)}</span></p>
                            )}
                            {account.next_payment_due_date && (
                              <p>Due date: <span className="font-medium text-gray-800">{formatDate(account.next_payment_due_date)}</span></p>
                            )}
                            {account.minimum_payment_amount != null && account.minimum_payment_amount > 0 && (
                              <p>Min. payment: {formatCurrency(account.minimum_payment_amount)}</p>
                            )}
                            {account.is_overdue && (
                              <p className="text-amber-600 font-medium">Payment overdue</p>
                            )}
                            {account.statement_balance == null && account.next_payment_due_date == null && (
                              <p className="text-gray-500 italic">Reconnect to see payment due date</p>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                    {['missing', 'held', 'replacement'].includes(account.review_state) && account.is_owner !== false && (
                      <StaleAccountPrompt
                        account={account}
                        onReconnect={handleReconnect}
                        onChanged={loadAccounts}
                        promptNonce={staleFocus && staleFocus.itemId === account.item_id ? staleFocus.nonce : 0}
                      />
                    )}
                  </div>
                ))}
              </div>

            </div>
          )
        })}

          {accounts.length === 0 && (
            <div className="card text-center py-12">
              <p className="text-gray-600 mb-4">No accounts connected yet.</p>
              <PlaidLink onSuccess={handleLinkSuccess} />
            </div>
          )}
        </div>
      </div>

      {/* Right side - Transaction panel. Fixed so it stays visible at any scroll; in-flow placeholder keeps layout from shifting. */}
      {expandedAccount && (
        <>
        <div className="hidden md:block w-[32rem] flex-shrink-0 min-h-screen" />
          <div className="fixed inset-0 z-40 md:right-4 md:top-16 md:bottom-auto md:left-auto md:z-10 md:w-[32rem] md:max-h-[calc(100vh-2rem)]">
          <div className="card flex h-full max-h-full flex-col overflow-hidden p-0 md:max-h-[calc(100vh-2rem)]">
            {/* Header above scroll area so it stays visible when list scrolls; sticky top-0 keeps it fixed if card were ever the scroll container */}
            <div className="sticky top-0 z-10 flex flex-shrink-0 items-center justify-between border-b border-gray-200 bg-white px-6 py-4">
              <h2 className="text-xl font-bold">Transactions</h2>
              <button 
                onClick={() => setExpandedAccount(null)}
                className="text-gray-400 hover:text-gray-600"
              >
                ✕
              </button>
            </div>
            
            {loadingTransactions[expandedAccount] ? (
              <p className="text-sm text-gray-600 text-center py-8 px-6">Loading transactions...</p>
            ) : accountTransactions[expandedAccount]?.length > 0 ? (
              <div className="min-h-0 flex-1 space-y-2 overflow-y-auto px-6 pt-4 pb-6">
                {accountTransactions[expandedAccount].map((txn: any) => (
                  <div key={txn.id} className="pb-3 border-b border-gray-200 last:border-b-0">
                    <div className="flex justify-between items-start">
                      <div className="flex-1">
                        <div className="flex items-center gap-2 mb-1">
                          <p className="font-medium">{txn.merchant || 'Unknown'}</p>
                          {/* Online/In-store tag */}
                          {txn.is_online !== null && txn.is_online !== undefined && (
                            <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                              txn.is_online 
                                ? 'bg-blue-100 text-blue-700' 
                                : 'bg-green-100 text-green-700'
                            }`}>
                              {txn.is_online ? '🌐 Online' : '🏪 In-Store'}
                            </span>
                          )}
                          {/* Location tag */}
                          {(txn.city || txn.state || txn.country) && (
                            <span className="text-xs px-2 py-0.5 rounded-full bg-gray-100 text-gray-700 font-medium">
                              📍 {[txn.city, txn.state, txn.country].filter(Boolean).join(', ')}
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-gray-500 mt-1">
                          {/* Use authorized date (pending_at) if available, fallback to posted_at */}
                          {txn.pending_at ? formatDate(txn.pending_at) : (txn.posted_at ? formatDate(txn.posted_at) : 'No date')}
                          {txn.is_pending && (
                            <span className="ml-2 text-xs px-2 py-0.5 rounded-full bg-yellow-100 text-yellow-700 font-medium">
                              Pending
                            </span>
                          )}
                        </p>
                        {txn.category && (
                          <p className="text-xs text-gray-500 mt-1">{txn.category}</p>
                        )}
                      </div>
                      <p className={`font-semibold text-lg ml-3 ${parseFloat(txn.amount) >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                        {formatCurrency(txn.amount)}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-600 text-center py-8 px-6">No transactions found</p>
            )}
          </div>
          </div>
        </>
      )}
    </div>
  )
}

// useSearchParams needs a Suspense boundary for the production build.
export default function AccountsPage() {
  return (
    <Suspense fallback={null}>
      <AccountsPageContent />
    </Suspense>
  )
}
