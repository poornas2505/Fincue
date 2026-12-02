'use client'

import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { InstitutionLogo } from '@/components/InstitutionLogo'

interface User {
  id: string
  email: string
  name: string | null
  tier: 'Basic' | 'Plus' | 'Pro'
  has_password?: boolean
}

export default function SettingsPage() {
  const [user, setUser] = useState<User | null>(null)
  const [items, setItems] = useState<any[]>([])
  const [connectionsLoading, setConnectionsLoading] = useState(true)
  const [loading, setLoading] = useState(false)
  const [userLoading, setUserLoading] = useState(true)
  const [userError, setUserError] = useState<string | null>(null)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [passwordSaving, setPasswordSaving] = useState(false)
  const [passwordMessage, setPasswordMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null)
  // Drive (commented out – uncomment when enabling Save to Drive)
  // const [driveConnected, setDriveConnected] = useState(false)
  // const [driveLoading, setDriveLoading] = useState(false)
  // const [driveMessage, setDriveMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  useEffect(() => {
    loadUserInfo()
    loadConnections()
  }, [])

  // useEffect(() => {
  //   const checkDrive = async () => {
  //     try {
  //       const st = await api.getDriveStatus()
  //       setDriveConnected(st.connected)
  //     } catch {
  //       setDriveConnected(false)
  //     }
  //   }
  //   if (!userLoading) checkDrive()
  // }, [userLoading])

  const loadUserInfo = async () => {
    setUserLoading(true)
    setUserError(null)
    try {
      const userData = await api.getCurrentUser()
      console.log('Loaded user data:', userData)
      setUser(userData)
    } catch (error: any) {
      console.error('Failed to load user info:', error)
      setUserError(error.message || 'Failed to load user information')
    } finally {
      setUserLoading(false)
    }
  }

  const loadConnections = async () => {
    setConnectionsLoading(true)
    try {
      const accounts = await api.getAccounts()
      const byItem = new Map<string, any>()
      for (const account of accounts) {
        if (!account.item_id) continue
        const existing = byItem.get(account.item_id)
        if (existing) {
          existing.account_count += 1
          continue
        }
        byItem.set(account.item_id, {
          id: account.item_id,
          institution_name: account.institution_name,
          institution_logo: account.institution_logo,
          institution_id: account.institution_id,
          account_count: 1,
        })
      }
      setItems(Array.from(byItem.values()))
    } catch (error) {
      console.error('Failed to load connected accounts:', error)
    } finally {
      setConnectionsLoading(false)
    }
  }

  const handleChangePassword = async (event: React.FormEvent) => {
    event.preventDefault()
    setPasswordMessage(null)
    if (newPassword.length < 8) {
      setPasswordMessage({ type: 'error', text: 'The new password must be at least 8 characters.' })
      return
    }
    if (newPassword !== confirmPassword) {
      setPasswordMessage({ type: 'error', text: 'The new passwords do not match.' })
      return
    }
    setPasswordSaving(true)
    try {
      await api.changePassword(currentPassword, newPassword)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setPasswordMessage({ type: 'success', text: 'Password changed. Your other devices have been signed out.' })
    } catch (error: any) {
      setPasswordMessage({ type: 'error', text: error.message || 'Could not change the password.' })
    } finally {
      setPasswordSaving(false)
    }
  }

  const handleRemoveItem = async (itemId: string) => {
    if (!confirm('Are you sure you want to disconnect this account?')) {
      return
    }

    setLoading(true)
    try {
      await api.removeItem(itemId)
      setItems(items.filter((item) => item.id !== itemId))
      alert('Account disconnected successfully')
    } catch (error) {
      console.error('Failed to remove item:', error)
      alert('Failed to disconnect account')
    } finally {
      setLoading(false)
    }
  }

  // const fileToBase64 = (file: File): Promise<string> => ...
  // const handleSaveFileToDrive = async (file: File) => { ... }
  // const handleExportAndSaveToDrive = async (type: ...) => { ... }

  const getTierColor = (tier: string) => {
    switch (tier) {
      case 'Basic':
        return 'bg-gray-100 text-gray-800'
      case 'Plus':
        return 'bg-blue-100 text-blue-800'
      case 'Pro':
        return 'bg-purple-100 text-purple-800'
      default:
        return 'bg-gray-100 text-gray-800'
    }
  }

  const getTierFeatures = (tier: string) => {
    switch (tier) {
      case 'Basic':
        return {
          name: 'Basic',
          history: 'Last 3 months of history',
          price: 'Free',
          features: ['Transaction history (3 months)', 'Account management', 'Basic insights']
        }
      case 'Plus':
        return {
          name: 'Plus',
          history: 'Last 3 months of history',
          price: '$9.99/month',
          features: ['Transaction history (3 months)', 'Account management', 'Advanced insights', 'Priority support']
        }
      case 'Pro':
        return {
          name: 'Pro',
          history: 'Full history',
          price: '$19.99/month',
          features: ['Full transaction history', 'Account management', 'Advanced insights', 'Priority support', 'Export capabilities']
        }
      default:
        return null
    }
  }

  const currentTierInfo = user ? getTierFeatures(user.tier) : null

  return (
    <div>
      <div className="sticky top-28 md:top-16 z-10 -mx-0 border-b border-gray-200 bg-gray-50 pb-4 pt-0 mb-6">
        <h1 className="text-3xl font-bold">Settings</h1>
      </div>

      <div className="space-y-6">
        {/* Account Tier Section */}
        {userLoading && (
          <div className="card">
            <p className="text-gray-600">Loading account information...</p>
          </div>
        )}
        
        {userError && (
          <div className="card bg-red-50 border border-red-200">
            <p className="text-red-800">Error: {userError}</p>
            <button 
              onClick={loadUserInfo}
              className="mt-2 text-sm text-red-600 hover:text-red-800 underline"
            >
              Retry
            </button>
          </div>
        )}
        
        {!userLoading && !userError && user && (
          <div className="card">
            <h2 className="text-xl font-semibold mb-4">Account Plan</h2>
            
            <div className="mb-6">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <p className="text-sm text-gray-600 mb-1">Current Plan</p>
                  <div className="flex items-center gap-3">
                    <span className={`px-3 py-1 rounded text-sm font-medium ${getTierColor(user.tier)}`}>
                      {user.tier}
                    </span>
                    {currentTierInfo && (
                      <span className="text-sm text-gray-600">
                        {currentTierInfo.price}
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {currentTierInfo && (
                <div className="bg-gray-50 rounded-lg p-4 mb-4">
                  <p className="text-sm font-medium text-gray-700 mb-2">Your Plan Includes:</p>
                  <ul className="text-sm text-gray-600 space-y-1">
                    {currentTierInfo.features.map((feature, idx) => (
                      <li key={idx} className="flex items-center gap-2">
                        <span className="text-green-600">✓</span>
                        {feature}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {/* Available plans. Plan changes are made by an admin, not from this page. */}
            <div>
              <p className="text-sm font-medium text-gray-700 mb-3">Available Plans:</p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 sm:gap-4">
                {['Basic', 'Plus', 'Pro'].map((tier) => {
                  const tierInfo = getTierFeatures(tier)
                  if (!tierInfo) return null
                  
                  const isCurrent = user.tier === tier

                  return (
                    <div
                      key={tier}
                      className={`border rounded-lg p-4 ${
                        isCurrent ? 'border-primary bg-primary/5' : 'border-gray-200'
                      }`}
                    >
                      <div className="mb-2">
                        <h3 className="font-semibold">{tierInfo.name}</h3>
                        {isCurrent && (
                          <span className="mt-1 inline-block text-xs bg-primary text-gray-900 px-2 py-1 rounded">
                            Current
                          </span>
                        )}
                      </div>
                      <p className="text-lg font-bold mb-2">{tierInfo.price}</p>
                      <p className="text-xs text-gray-600">{tierInfo.history}</p>
                    </div>
                  )
                })}
              </div>
              <p className="mt-3 text-sm text-gray-600">
                To change your plan, contact BeeWise support.
              </p>
            </div>
          </div>
        )}
        {!userLoading && !userError && user && (
          <div className="card">
            <h2 className="text-xl font-semibold mb-4">Password</h2>
            {user.has_password ? (
              <form onSubmit={handleChangePassword} className="max-w-sm space-y-3">
                <p className="text-gray-600">
                  Changing your password signs you out on every other device.
                </p>
                <div>
                  <label htmlFor="current-password" className="block text-sm font-medium text-gray-700 mb-1">
                    Current password
                  </label>
                  <input
                    id="current-password"
                    type="password"
                    autoComplete="current-password"
                    required
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    className="w-full rounded border border-gray-300 px-3 py-2"
                  />
                </div>
                <div>
                  <label htmlFor="new-password" className="block text-sm font-medium text-gray-700 mb-1">
                    New password
                  </label>
                  <input
                    id="new-password"
                    type="password"
                    autoComplete="new-password"
                    required
                    minLength={8}
                    maxLength={128}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="w-full rounded border border-gray-300 px-3 py-2"
                  />
                </div>
                <div>
                  <label htmlFor="confirm-password" className="block text-sm font-medium text-gray-700 mb-1">
                    Confirm new password
                  </label>
                  <input
                    id="confirm-password"
                    type="password"
                    autoComplete="new-password"
                    required
                    minLength={8}
                    maxLength={128}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="w-full rounded border border-gray-300 px-3 py-2"
                  />
                </div>
                {passwordMessage && (
                  <p
                    role="status"
                    className={`text-sm ${passwordMessage.type === 'success' ? 'text-green-700' : 'text-red-700'}`}
                  >
                    {passwordMessage.text}
                  </p>
                )}
                <button type="submit" disabled={passwordSaving} className="btn-secondary">
                  {passwordSaving ? 'Saving...' : 'Change password'}
                </button>
              </form>
            ) : (
              <p className="text-gray-600">
                This account signs in with Google, so it has no password here.
              </p>
            )}
          </div>
        )}
        <div className="card">
          <h2 className="text-xl font-semibold mb-4">Connected Accounts</h2>
          <p className="text-gray-600 mb-4">
            Manage your connected financial institutions
          </p>

          <div className="space-y-3">
            {items.map((item) => (
              <div key={item.id} className="flex flex-col gap-3 rounded border p-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-center gap-3">
                  <InstitutionLogo 
                    institutionLogo={item.institution_logo}
                    institutionId={item.institution_id}
                    institutionName={item.institution_name}
                  />
                  <div>
                    <p className="font-medium">{item.institution_name}</p>
                    <p className="text-sm text-gray-600">
                      {item.account_count} {item.account_count === 1 ? 'account' : 'accounts'}
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => handleRemoveItem(item.id)}
                  disabled={loading}
                  className="text-red-600 hover:text-red-700 font-medium"
                >
                  Disconnect
                </button>
              </div>
            ))}

            {connectionsLoading && (
              <p className="text-gray-600">Loading connected accounts...</p>
            )}

            {!connectionsLoading && items.length === 0 && (
              <p className="text-gray-600">No connected accounts</p>
            )}
          </div>
        </div>

        <div className="card">
          <h2 className="text-xl font-semibold mb-4">Data Export</h2>
          <p className="text-gray-600 mb-4">
            Download your financial data as CSV files
          </p>
          <div className="flex flex-col gap-3 sm:flex-row">
            <button
              onClick={() => api.downloadExport('transactions').catch((err) => alert(`Export failed: ${err.message}`))}
              className="btn-secondary w-full sm:w-auto"
            >
              Export Transactions
            </button>
            <button
              onClick={() => api.downloadExport('holdings').catch((err) => alert(`Export failed: ${err.message}`))}
              className="btn-secondary w-full sm:w-auto"
            >
              Export Holdings
            </button>
            <button
              onClick={() => api.downloadExport('inv_txns').catch((err) => alert(`Export failed: ${err.message}`))}
              className="btn-secondary w-full sm:w-auto"
            >
              Export Investment Transactions
            </button>
          </div>
        </div>

        {/* Google Drive card – uncomment when enabling Save to Drive */}
        {/* <div className="card"> ... </div> */}
      </div>
    </div>
  )
}

