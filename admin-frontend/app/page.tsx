'use client'

import { useEffect, useState } from 'react'
import { adminApi } from '@/lib/api'
import { formatDate } from '@/lib/utils'
import { useRouter } from 'next/navigation'

interface User {
  id: string
  email: string
  name: string | null
  tier: 'Basic' | 'Plus' | 'Pro'
  is_active: boolean
  created_at: string
  items_count: number
  accounts_count: number
  transactions_count: number
}

interface Stats {
  users: {
    total: number
    basic: number
    plus: number
    pro: number
  }
  items: {
    total: number
  }
  accounts: {
    total: number
  }
  transactions: {
    total: number
  }
}

export default function AdminPage() {
  const router = useRouter()
  const [users, setUsers] = useState<User[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [loading, setLoading] = useState(true)
  const [filters, setFilters] = useState({
    tier: '' as string,
    search: '',
  })
  const [updatingTier, setUpdatingTier] = useState<string | null>(null)
  const [isAuthenticated, setIsAuthenticated] = useState(false)

  useEffect(() => {
    checkAuth()
  }, [])

  useEffect(() => {
    if (isAuthenticated) {
      // Load stats on initial auth only
      loadData()
    }
  }, [isAuthenticated])

  useEffect(() => {
    if (isAuthenticated) {
      // Load users when filters change (this will also run on initial auth, but loadData handles initial load)
      loadUsers()
    }
  }, [filters])

  const checkAuth = () => {
    const token = adminApi.getToken()
    if (token) {
      setIsAuthenticated(true)
    } else {
      setIsAuthenticated(false)
    }
  }

  const handleLogin = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const formData = new FormData(e.currentTarget)
    const email = formData.get('email') as string
    const password = formData.get('password') as string

    try {
      await adminApi.login(email, password)
      setIsAuthenticated(true)
    } catch (error: any) {
      console.error('Login failed:', error)
      alert(`Login failed: ${error.message || 'Unknown error'}`)
    }
  }

  const handleLogout = async () => {
    await adminApi.logout()
    setIsAuthenticated(false)
    setUsers([])
    setStats(null)
  }

  const loadData = async () => {
    try {
      setLoading(true)
      const [usersData, statsData] = await Promise.all([
        adminApi.getUsers(),
        adminApi.getStats(),
      ])
      setUsers(usersData)
      setStats(statsData)
    } catch (error: any) {
      console.error('Failed to load admin data:', error)
      if (error.detail?.detail === 'Admin access required') {
        alert('Admin access required. Please log in with an admin account.')
        handleLogout()
      }
    } finally {
      setLoading(false)
    }
  }

  const loadUsers = async () => {
    try {
      setLoading(true)
      const data = await adminApi.getUsers({
        tier: filters.tier || undefined,
        search: filters.search || undefined,
        limit: 1000,
      })
      setUsers(data)
    } catch (error) {
      console.error('Failed to load users:', error)
    } finally {
      setLoading(false)
    }
  }

  const handleTierChange = async (userId: string, newTier: string) => {
    if (!confirm(`Change user tier to ${newTier}? This will affect their transaction history access.`)) {
      return
    }

    setUpdatingTier(userId)
    try {
      const result = await adminApi.updateUserTier(userId, newTier)
      
      // Reload users with current filters and stats in parallel
      const [usersData, statsData] = await Promise.all([
        adminApi.getUsers({
          tier: filters.tier || undefined,
          search: filters.search || undefined,
          limit: 1000,
        }),
        adminApi.getStats()
      ])
      
      setUsers(usersData)
      setStats(statsData)
      
      let message = 'Tier updated successfully!'
      if (result.sync_triggered) {
        message += ' Full transaction history sync has been triggered.'
      }
      alert(message)
    } catch (error: any) {
      console.error('Failed to update tier:', error)
      const errorMessage = error?.detail?.detail || error?.message || 'Unknown error'
      alert(`Failed to update tier: ${errorMessage}`)
    } finally {
      setUpdatingTier(null)
    }
  }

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

  if (!isAuthenticated) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="card max-w-md w-full">
          <h1 className="text-2xl font-bold mb-6 text-center">BeeWise Admin Login</h1>
          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Email
              </label>
              <input
                type="email"
                name="email"
                required
                className="w-full px-4 py-2 border rounded"
                autoComplete="username"
                placeholder="you@example.com"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Password
              </label>
              <input
                type="password"
                name="password"
                required
                autoComplete="current-password"
                className="w-full px-4 py-2 border rounded"
              />
            </div>
            <button type="submit" className="w-full btn-primary">
              Login
            </button>
          </form>
        </div>
      </div>
    )
  }

  if (loading) {
    return <div className="p-8">Loading...</div>
  }

  return (
    <div className="p-8">
      <div className="mb-8 flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold mb-2">BeeWise Admin Dashboard</h1>
          <p className="text-gray-600">Manage users and platform settings</p>
        </div>
        <button onClick={handleLogout} className="btn-secondary">
          Sign Out
        </button>
      </div>

      {/* Stats Overview */}
      {stats && (
        <div className="grid grid-cols-4 gap-4 mb-8">
          <div className="card">
            <div className="text-sm text-gray-600 mb-1">Total Users</div>
            <div className="text-2xl font-bold">{stats.users.total}</div>
            <div className="text-xs text-gray-500 mt-2">
              Basic: {stats.users.basic} | Plus: {stats.users.plus} | Pro: {stats.users.pro}
            </div>
          </div>
          <div className="card">
            <div className="text-sm text-gray-600 mb-1">Active Items</div>
            <div className="text-2xl font-bold">{stats.items.total}</div>
          </div>
          <div className="card">
            <div className="text-sm text-gray-600 mb-1">Total Accounts</div>
            <div className="text-2xl font-bold">{stats.accounts.total}</div>
          </div>
          <div className="card">
            <div className="text-sm text-gray-600 mb-1">Total Transactions</div>
            <div className="text-2xl font-bold">{stats.transactions.total.toLocaleString()}</div>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="card mb-6">
        <div className="flex gap-4">
          <div className="flex-1">
            <label className="block text-sm font-medium text-gray-700 mb-1">Search</label>
            <input
              type="text"
              placeholder="Search by email or name..."
              value={filters.search}
              onChange={(e) => setFilters({ ...filters, search: e.target.value })}
              className="w-full px-4 py-2 border rounded"
            />
          </div>
          <div className="w-48">
            <label className="block text-sm font-medium text-gray-700 mb-1">Filter by Tier</label>
            <select
              value={filters.tier}
              onChange={(e) => setFilters({ ...filters, tier: e.target.value })}
              className="w-full px-4 py-2 border rounded"
            >
              <option value="">All Tiers</option>
              <option value="Basic">Basic</option>
              <option value="Plus">Plus</option>
              <option value="Pro">Pro</option>
            </select>
          </div>
        </div>
      </div>

      {/* Users Table */}
      <div className="card">
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b">
                <th className="text-left py-3 px-4 font-semibold">Email</th>
                <th className="text-left py-3 px-4 font-semibold">Name</th>
                <th className="text-left py-3 px-4 font-semibold">Tier</th>
                <th className="text-left py-3 px-4 font-semibold">Items</th>
                <th className="text-left py-3 px-4 font-semibold">Accounts</th>
                <th className="text-left py-3 px-4 font-semibold">Transactions</th>
                <th className="text-left py-3 px-4 font-semibold">Created</th>
                <th className="text-left py-3 px-4 font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.id} className="border-b hover:bg-gray-50">
                  <td className="py-3 px-4">{user.email}</td>
                  <td className="py-3 px-4">{user.name || '-'}</td>
                  <td className="py-3 px-4">
                    <span className={`px-2 py-1 rounded text-xs font-medium ${getTierColor(user.tier)}`}>
                      {user.tier}
                    </span>
                  </td>
                  <td className="py-3 px-4">{user.items_count}</td>
                  <td className="py-3 px-4">{user.accounts_count}</td>
                  <td className="py-3 px-4">{user.transactions_count.toLocaleString()}</td>
                  <td className="py-3 px-4 text-sm text-gray-600">
                    {formatDate(user.created_at)}
                  </td>
                  <td className="py-3 px-4">
                    <select
                      value={user.tier}
                      onChange={(e) => handleTierChange(user.id, e.target.value)}
                      disabled={updatingTier === user.id}
                      className="px-3 py-1 border rounded text-sm"
                    >
                      <option value="Basic">Basic</option>
                      <option value="Plus">Plus</option>
                      <option value="Pro">Pro</option>
                    </select>
                    {updatingTier === user.id && (
                      <span className="ml-2 text-xs text-gray-500">Updating...</span>
                    )}
                  </td>
                </tr>
              ))}
              {users.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-gray-500">
                    No users found
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

