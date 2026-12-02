'use client'

import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { formatCurrency, formatDate } from '@/lib/utils'

export default function ActivityPage() {
  const [transactions, setTransactions] = useState<any[]>([])
  const [accounts, setAccounts] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [filters, setFilters] = useState({
    merchant: '',
    category: '',
    account_id: '',
  })
  
  // Trip tracking
  const [selectedTransaction, setSelectedTransaction] = useState<any | null>(null)
  const [showTripModal, setShowTripModal] = useState(false)
  const [tripDates, setTripDates] = useState({ start: '', end: '' })
  const [tripName, setTripName] = useState('')
  const [tripLocation, setTripLocation] = useState('')
  const [confirmingTrip, setConfirmingTrip] = useState(false)

  useEffect(() => {
    loadAccounts()
    loadTransactions()
  }, [])

  const loadAccounts = async () => {
    try {
      const data = await api.getAccounts()
      setAccounts(data)
    } catch (error) {
      console.error('Failed to load accounts:', error)
    }
  }


  const loadTransactions = async () => {
    try {
      // Pro users get 2 years, Basic/Plus get 3 months (handled by backend)
      // But we request 2 years for Pro to ensure we get all data
      // Backend will filter based on tier
      const twoYearsAgo = new Date()
      twoYearsAgo.setFullYear(twoYearsAgo.getFullYear() - 2)
      const fromDate = twoYearsAgo.toISOString().split('T')[0] // Format as YYYY-MM-DD
      
      // Fetch all transactions (backend handles pagination internally)
      const data = await api.getTransactions({ 
        from_date: fromDate,
        account_id: filters.account_id || undefined,
        all: true // Request all transactions, backend will handle pagination
      })
      setTransactions(data)
    } catch (error) {
      console.error('Failed to load transactions:', error)
    } finally {
      setLoading(false)
    }
  }

  const handleSearch = async () => {
    setLoading(true)
    try {
      // Pro users get 2 years, Basic/Plus get 3 months (handled by backend)
      const twoYearsAgo = new Date()
      twoYearsAgo.setFullYear(twoYearsAgo.getFullYear() - 2)
      const fromDate = twoYearsAgo.toISOString().split('T')[0]
      
      // Fetch all matching transactions (backend handles pagination internally)
      const data = await api.getTransactions({
        from_date: fromDate,
        merchant: filters.merchant || undefined,
        category: filters.category || undefined,
        account_id: filters.account_id || undefined,
        all: true, // Request all matching transactions
      })
      setTransactions(data)
    } catch (error) {
      console.error('Failed to search transactions:', error)
    } finally {
      setLoading(false)
    }
  }

  const downloadCSV = () => {
    api.downloadExport('transactions').catch((err) => alert(`Export failed: ${err.message}`))
  }
  
  const isTravelCategory = (category: string | null | undefined): boolean => {
    if (!category) return false
    const travelCategories = [
      'Travel', 'Hotels', 'Airlines', 'Air Travel', 'Lodging',
      'Rental Car', 'Car Rental', 'Taxi', 'Rideshare', 'Cruise',
      'Travel Agent', 'Vacation', 'Resort'
    ]
    return travelCategories.some(tc => category.toLowerCase().includes(tc.toLowerCase()))
  }
  
  const handleTrackTrip = async (transaction: any) => {
    setSelectedTransaction(transaction)
    setTripDates({ start: '', end: '' })
    setTripName('')
    
    // Pre-fill location from transaction if available
    if (transaction.city || transaction.state || transaction.country) {
      const locationParts = [transaction.city, transaction.state, transaction.country].filter(Boolean)
      setTripLocation(locationParts.join(', ') || '')
    } else {
      setTripLocation('')
    }
    
    setShowTripModal(true)
  }
  
  const handleConfirmTrip = async () => {
    if (!selectedTransaction || !tripDates.start || !tripDates.end || !tripLocation) {
      alert('Please fill in all required fields: trip start date, end date, and location')
      return
    }
    
    setConfirmingTrip(true)
    try {
      await api.confirmTrip({
        name: tripName || undefined,
        location: tripLocation,
        start_date: tripDates.start,
        end_date: tripDates.end,
        transaction_ids: [selectedTransaction.id]
      })
      
      setShowTripModal(false)
      setSelectedTransaction(null)
      
      // Reload transactions to show updated trip link
      await loadTransactions()
    } catch (error: any) {
      console.error('Failed to confirm trip:', error)
      alert(error.message || 'Failed to create trip')
    } finally {
      setConfirmingTrip(false)
    }
  }

  if (loading && transactions.length === 0) {
    return <div>Loading...</div>
  }

  return (
    <div>
      <div className="sticky top-28 md:top-16 z-10 -mx-0 mb-6 space-y-4 border-b border-gray-200 bg-gray-50 pb-4 pt-0">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold md:text-3xl">Activity</h1>
          <button onClick={downloadCSV} className="btn-secondary">
            Export CSV
          </button>
        </div>
        {/* Filters */}
        <div className="card !mb-0">
        <div className="flex flex-col gap-3 sm:flex-row">
          <select
            value={filters.account_id}
            onChange={(e) => setFilters({ ...filters, account_id: e.target.value })}
            className="px-4 py-2 border rounded bg-white"
          >
            <option value="">All Accounts</option>
            {accounts.map((account) => (
              <option key={account.id} value={account.id}>
                {account.name} {account.mask ? `(${account.mask})` : ''}
              </option>
            ))}
          </select>
          <input
            type="text"
            placeholder="Search merchant..."
            value={filters.merchant}
            onChange={(e) => setFilters({ ...filters, merchant: e.target.value })}
            className="flex-1 px-4 py-2 border rounded"
          />
          <input
            type="text"
            placeholder="Category..."
            value={filters.category}
            onChange={(e) => setFilters({ ...filters, category: e.target.value })}
            className="flex-1 px-4 py-2 border rounded"
          />
          <button onClick={handleSearch} className="btn-primary">
            Search
          </button>
        </div>
      </div>
      </div>

      {/* Transactions */}
      <div className="card">
        <div className="space-y-3">
          {transactions.map((txn) => (
            <div key={txn.id} className="flex items-start justify-between gap-3 py-3 border-b last:border-b-0">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <p className="font-medium">
                    {txn.merchant_normalized || txn.merchant || 'Unknown'}
                  </p>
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
                  {/* Trip tag */}
                  {txn.trip_id && (
                    <span className="text-xs px-2 py-0.5 rounded-full bg-purple-100 text-purple-700 font-medium">
                      ✈️ Trip
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <p className="text-sm text-gray-600">
                    {/* Use authorized date (pending_at) if available, fallback to posted_at */}
                    {txn.pending_at ? formatDate(txn.pending_at) : (txn.posted_at ? formatDate(txn.posted_at) : 'No date')}
                    {txn.is_pending && (
                      <span className="ml-2 text-xs px-2 py-0.5 rounded-full bg-yellow-100 text-yellow-700 font-medium">
                        Pending
                      </span>
                    )}
                    {txn.category && ` • ${txn.category}`}
                  </p>
                  {/* Track as Trip button for travel category transactions not already linked */}
                  {isTravelCategory(txn.category) && !txn.trip_id && (
                    <button
                      onClick={() => handleTrackTrip(txn)}
                      className="text-xs px-2 py-1 bg-blue-100 text-blue-700 rounded hover:bg-blue-200"
                    >
                      Track as Trip
                    </button>
                  )}
                </div>
              </div>
              <div className="shrink-0 text-right">
                <p className={`text-lg font-semibold ${
                  txn.amount >= 0 ? 'text-green-600' : 'text-red-600'
                }`}>
                  {formatCurrency(txn.amount)}
                </p>
              </div>
            </div>
          ))}

          {transactions.length === 0 && (
            <p className="text-center text-gray-600 py-8">
              No transactions found.
            </p>
          )}
        </div>
      </div>
      
      {/* Trip Creation Modal */}
      {showTripModal && selectedTransaction && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg p-6 max-w-md w-full mx-4">
            <h3 className="text-xl font-bold mb-4">Track Trip Expense</h3>
            <p className="text-sm text-gray-600 mb-4">
              Transaction: <strong>{selectedTransaction.merchant_normalized || selectedTransaction.merchant}</strong> ({formatCurrency(Math.abs(selectedTransaction.amount))})
            </p>
            
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">Trip Label (Optional)</label>
                <input
                  type="text"
                  value={tripName}
                  onChange={(e) => setTripName(e.target.value)}
                  placeholder="e.g., Summer Vacation, Business Trip"
                  className="w-full px-3 py-2 border rounded-lg"
                />
                <p className="text-xs text-gray-500 mt-1">Give your trip a name to easily identify it</p>
              </div>
              
              <div>
                <label className="block text-sm font-medium mb-1">Trip Location *</label>
                <input
                  type="text"
                  value={tripLocation}
                  onChange={(e) => setTripLocation(e.target.value)}
                  placeholder="e.g., California, New York, NY, Hawaii, Paris, France"
                  className="w-full px-3 py-2 border rounded-lg"
                />
                <p className="text-xs text-gray-500 mt-1">Where did you travel? (city, state, country, etc.)</p>
              </div>
              
              <div>
                <label className="block text-sm font-medium mb-1">Trip Start Date *</label>
                <input
                  type="date"
                  value={tripDates.start}
                  onChange={(e) => setTripDates({ ...tripDates, start: e.target.value })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <div>
                <label className="block text-sm font-medium mb-1">Trip End Date *</label>
                <input
                  type="date"
                  value={tripDates.end}
                  onChange={(e) => setTripDates({ ...tripDates, end: e.target.value })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <p className="text-xs text-gray-500">
                All in-store expenses during these dates will be automatically linked to this trip.
              </p>
            </div>
            
            <div className="flex gap-3 mt-6">
              <button
                onClick={() => {
                  setShowTripModal(false)
                  setSelectedTransaction(null)
                }}
                className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmTrip}
                disabled={confirmingTrip || !tripDates.start || !tripDates.end || !tripLocation}
                className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
              >
                {confirmingTrip ? 'Creating...' : 'Create Trip'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

