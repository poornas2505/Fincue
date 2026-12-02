'use client'

import { useEffect, useState, useCallback, useMemo, useRef } from 'react'
import { api } from '@/lib/api'
import { formatCurrency, formatDate } from '@/lib/utils'
import {
  LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer
} from 'recharts'
import { SankeyDiagram } from '@/components/SankeyDiagram'

function ExpensesTrendTooltip({ active, payload, label }: { active?: boolean; payload?: any[]; label?: string }) {
  if (!active || !payload || payload.length === 0) return null
  const rows = payload.filter((item) => item && item.dataKey !== 'expenses')
  const shown = rows.length > 0 ? rows : payload
  const total = shown.reduce((sum, item) => sum + (Number(item.value) || 0), 0)
  return (
    <div style={{
      backgroundColor: 'white',
      border: '1px solid #e5e7eb',
      borderRadius: '8px',
      boxShadow: '0 4px 6px -1px rgba(0, 0, 0, 0.1)',
      padding: '12px',
      minWidth: '180px',
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: '16px', fontWeight: 600, color: '#111827', marginBottom: shown.length > 1 ? '8px' : 0 }}>
        <span>{label}</span>
        <span>{formatCurrency(total)}</span>
      </div>
      {shown.length > 1 && shown.map((item) => (
        <div key={String(item.dataKey || item.name)} style={{ display: 'flex', justifyContent: 'space-between', gap: '16px', fontSize: '13px', color: '#374151', marginTop: '4px' }}>
          <span>
            <span style={{ display: 'inline-block', width: '8px', height: '8px', borderRadius: '999px', background: item.color, marginRight: '6px' }} />
            {item.name}
          </span>
          <span>{formatCurrency(Number(item.value) || 0)}</span>
        </div>
      ))}
    </div>
  )
}

export default function InsightsPage() {
  const [accounts, setAccounts] = useState<any[]>([])
  const [monthlyBalances, setMonthlyBalances] = useState<any[]>([])
  const [monthlyExpenses, setMonthlyExpenses] = useState<any[]>([])
  const [categoryBreakdown, setCategoryBreakdown] = useState<any>(null)
  const [subscriptions, setSubscriptions] = useState<any[]>([])
  const [trips, setTrips] = useState<any[]>([])
  const [selectedExpenseCategories, setSelectedExpenseCategories] = useState<string[]>([])
  const [allExpenses, setAllExpenses] = useState(true)
  const [categoryMenuOpen, setCategoryMenuOpen] = useState(false)
  const categoryMenuRef = useRef<HTMLDivElement>(null)
  const [monthModalTitle, setMonthModalTitle] = useState('Expenses')
  const [merchantName, setMerchantName] = useState<string>('')
  const [merchantExpenses, setMerchantExpenses] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  
  // Filters for category breakdown
  const [selectedAccount, setSelectedAccount] = useState<string>('')
  const [dateRange, setDateRange] = useState({
    start: new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString().split('T')[0],
    end: new Date().toISOString().split('T')[0]
  })

  // Modal state for viewing category transactions
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null)
  const [categoryTransactions, setCategoryTransactions] = useState<any[]>([])
  const [loadingTransactions, setLoadingTransactions] = useState(false)
  
  // Modal state for viewing month transactions from bar chart
  const [selectedMonth, setSelectedMonth] = useState<string | null>(null)
  const [monthTransactions, setMonthTransactions] = useState<any[]>([])
  const [loadingMonthTransactions, setLoadingMonthTransactions] = useState(false)
  
  // Trip detection from travel category
  const [travelTransactions, setTravelTransactions] = useState<any[]>([])
  const [dismissedTravelTransactions, setDismissedTravelTransactions] = useState<Set<number>>(new Set())
  const [selectedTravelTransaction, setSelectedTravelTransaction] = useState<any | null>(null)
  const [showTripModal, setShowTripModal] = useState(false)
  const [tripDates, setTripDates] = useState({ start: '', end: '' })
  const [tripName, setTripName] = useState('')
  const [tripLocation, setTripLocation] = useState('')
  const [confirmingTrip, setConfirmingTrip] = useState(false)
  const [expandedTripId, setExpandedTripId] = useState<string | null>(null)
  const [tripTransactions, setTripTransactions] = useState<{ [tripId: string]: any[] }>({})
  const [loadingTripTransactions, setLoadingTripTransactions] = useState<{ [tripId: string]: boolean }>({})
  const [editingTrip, setEditingTrip] = useState<any | null>(null)
  const [showEditTripModal, setShowEditTripModal] = useState(false)
  const [editTripName, setEditTripName] = useState('')
  const [editTripLocation, setEditTripLocation] = useState('')
  const [editTripDates, setEditTripDates] = useState({ start: '', end: '' })
  const [updatingTrip, setUpdatingTrip] = useState(false)
  const [existingTrips, setExistingTrips] = useState<any[]>([])
  const [loadingExistingTrips, setLoadingExistingTrips] = useState(false)
  const [selectedExistingTripId, setSelectedExistingTripId] = useState<string>('')
  const [showRemoveConfirmModal, setShowRemoveConfirmModal] = useState(false)
  const [transactionToRemove, setTransactionToRemove] = useState<{ tripId: string; transactionId: number; merchant: string } | null>(null)
  const [removingTransaction, setRemovingTransaction] = useState(false)
  const [showDeleteTripModal, setShowDeleteTripModal] = useState(false)
  const [tripToDelete, setTripToDelete] = useState<any | null>(null)
  const [deletingTrip, setDeletingTrip] = useState(false)
  const [activeTab, setActiveTab] = useState<string>('cashflow')
  
  // Track which tabs have been loaded
  const [loadedTabs, setLoadedTabs] = useState<Set<string>>(new Set())
  const [loadingTabs, setLoadingTabs] = useState<{ [key: string]: boolean }>({})
  
  // Time period selectors (independent per section)
  const [balanceTimePeriod, setBalanceTimePeriod] = useState<string>('12M') // Balance trend
  const [expensesTimePeriod, setExpensesTimePeriod] = useState<string>('12M') // Expenses trend

  useEffect(() => {
    if (!categoryMenuOpen) return
    const closeOnOutside = (event: MouseEvent) => {
      if (!categoryMenuRef.current?.contains(event.target as Node)) {
        setCategoryMenuOpen(false)
      }
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setCategoryMenuOpen(false)
    }
    document.addEventListener('mousedown', closeOnOutside)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('mousedown', closeOnOutside)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [categoryMenuOpen])

  // Calculate months based on time period
  const getMonthsForPeriod = (period: string): number => {
    switch (period) {
      case '3M':
        return 3
      case '12M':
        return 12
      case 'YTD':
        // Year to date - calculate months from Jan 1 to today
        const now = new Date()
        const jan1 = new Date(now.getFullYear(), 0, 1)
        const monthsDiff = (now.getFullYear() - jan1.getFullYear()) * 12 + (now.getMonth() - jan1.getMonth()) + 1
        return Math.max(monthsDiff, 1) // At least 1 month
      case 'ALL':
        return 120 // 10 years - should cover all time for most users
      default:
        return 12
    }
  }
  
  // Load Cashflow tab data (default/initial load)
  const loadCashflowData = async () => {
    if (loadedTabs.has('cashflow')) return
    
    setLoadingTabs(prev => ({ ...prev, cashflow: true }))
    try {
      const balanceMonths = getMonthsForPeriod(balanceTimePeriod)
      const expenseMonths = getMonthsForPeriod(expensesTimePeriod)
      // Load all data in parallel including category breakdown
      const [accountsData, balancesData, expensesData, categoryData] = await Promise.all([
        api.getAccounts(),
        api.getMonthlyBalances(balanceMonths),
        api.getMonthlyExpenses(expenseMonths),
        api.getCategoryBreakdown(
          dateRange.start,
          dateRange.end,
          selectedAccount || undefined
        ).catch(err => {
          console.error('Failed to load category breakdown:', err)
          return null
        })
      ])
      setAccounts(accountsData.filter((a: any) => a.type === 'credit' || a.type === 'depository'))
      setMonthlyBalances(balancesData)
      setMonthlyExpenses(expensesData)
      if (categoryData) {
        setCategoryBreakdown(categoryData)
      }
      
      setLoadedTabs(prev => new Set([...prev, 'cashflow']))
    } catch (error) {
      console.error('Failed to load cashflow data:', error)
    } finally {
      setLoadingTabs(prev => ({ ...prev, cashflow: false }))
      setLoading(false)
    }
  }
  
  // Load Trips tab data
  const loadTripsData = async () => {
    if (loadedTabs.has('trips')) return
    
    setLoadingTabs(prev => ({ ...prev, trips: true }))
    try {
      const [travelData, tripsData] = await Promise.all([
        api.detectTravelCategoryTransactions().catch(() => []),
        api.getTrips().catch(() => [])
      ])
      setTravelTransactions(travelData || [])
      setTrips(tripsData || [])
      setLoadedTabs(prev => new Set([...prev, 'trips']))
    } catch (error) {
      console.error('Failed to load trips data:', error)
    } finally {
      setLoadingTabs(prev => ({ ...prev, trips: false }))
    }
  }
  
  // Load Subscriptions tab data
  const loadSubscriptionsData = async () => {
    if (loadedTabs.has('subscriptions')) return
    
    setLoadingTabs(prev => ({ ...prev, subscriptions: true }))
    try {
      const subscriptionsData = await api.getSubscriptions(6)
      setSubscriptions(subscriptionsData)
      setLoadedTabs(prev => new Set([...prev, 'subscriptions']))
    } catch (error) {
      console.error('Failed to load subscriptions data:', error)
    } finally {
      setLoadingTabs(prev => ({ ...prev, subscriptions: false }))
    }
  }

  // Load Categories tab data (category breakdown is already loaded for cashflow, but we ensure it's loaded)
  const loadCategoriesData = async () => {
    if (loadedTabs.has('categories')) return
    
    setLoadingTabs(prev => ({ ...prev, categories: true }))
    try {
      // Categories tab uses categoryBreakdown which is loaded with cashflow
      // But if cashflow hasn't been loaded yet, load it now
      if (!loadedTabs.has('cashflow')) {
        await loadCashflowData()
      }
      setLoadedTabs(prev => new Set([...prev, 'categories']))
    } catch (error) {
      console.error('Failed to load categories data:', error)
    } finally {
      setLoadingTabs(prev => ({ ...prev, categories: false }))
    }
  }
  
  // Handle tab change and load data if needed
  const handleTabChange = (tab: string) => {
    setActiveTab(tab)
    
    // Load data for the selected tab if not already loaded
    if (tab === 'cashflow' && !loadedTabs.has('cashflow')) {
      loadCashflowData()
    } else if (tab === 'trips' && !loadedTabs.has('trips')) {
      loadTripsData()
    } else if (tab === 'subscriptions' && !loadedTabs.has('subscriptions')) {
      loadSubscriptionsData()
    } else if (tab === 'categories' && !loadedTabs.has('categories')) {
      loadCategoriesData()
    }
  }
  
  const handleTrackTrip = async (transaction: any) => {
    setSelectedTravelTransaction(transaction)
    setTripDates({ start: '', end: '' })
    setTripName('')
    setSelectedExistingTripId('')
    setExistingTrips([])
    
    // Try to get location from transaction if available
    try {
      const transactions = await api.getTransactions({ 
        from_date: transaction.date,
        to_date: transaction.date,
        all: true
      })
      const fullTxn = transactions.find((t: any) => t.id === transaction.id)
      if (fullTxn && (fullTxn.city || fullTxn.state || fullTxn.country)) {
        const locationParts = [fullTxn.city, fullTxn.state, fullTxn.country].filter(Boolean)
        setTripLocation(locationParts.join(', ') || '')
      } else {
        setTripLocation('')
      }
    } catch (error) {
      setTripLocation('')
    }
    
    // Fetch all existing trips so user can add this transaction to any trip
    setLoadingExistingTrips(true)
    try {
      const trips = await api.getTrips()
      setExistingTrips(trips || [])
    } catch (error) {
      console.error('Failed to load existing trips:', error)
      setExistingTrips([])
    } finally {
      setLoadingExistingTrips(false)
    }

    setShowTripModal(true)
  }
  
  const handleDismissTravelTransaction = (transactionId: number) => {
    setDismissedTravelTransactions(new Set([...dismissedTravelTransactions, transactionId]))
    setTravelTransactions(travelTransactions.filter(t => t.id !== transactionId))
  }
  
  const handleToggleTrip = async (tripId: string) => {
    if (expandedTripId === tripId) {
      // Collapse
      setExpandedTripId(null)
    } else {
      // Expand - load transactions if not already loaded
      setExpandedTripId(tripId)
      if (!tripTransactions[tripId]) {
        setLoadingTripTransactions({ ...loadingTripTransactions, [tripId]: true })
        try {
          const transactions = await api.getTransactions({ trip_id: tripId, all: true })
          setTripTransactions({ ...tripTransactions, [tripId]: transactions })
        } catch (error) {
          console.error('Failed to load trip transactions:', error)
        } finally {
          setLoadingTripTransactions({ ...loadingTripTransactions, [tripId]: false })
        }
      }
    }
  }
  
  const handleEditTrip = (trip: any) => {
    setEditingTrip(trip)
    setEditTripName(trip.name || '')
    setEditTripLocation(trip.location || '')
    setEditTripDates({
      start: trip.start_date,
      end: trip.end_date
    })
    setShowEditTripModal(true)
  }
  
  const handleUpdateTrip = async () => {
    if (!editingTrip) return
    
    setUpdatingTrip(true)
    try {
      const updates: any = {}
      if (editTripName !== editingTrip.name) {
        updates.name = editTripName || null
      }
      if (editTripLocation !== editingTrip.location) {
        updates.location = editTripLocation
      }
      if (editTripDates.start !== editingTrip.start_date) {
        updates.start_date = editTripDates.start
      }
      if (editTripDates.end !== editingTrip.end_date) {
        updates.end_date = editTripDates.end
      }
      
      if (Object.keys(updates).length > 0) {
        await api.updateTrip(editingTrip.id, updates)
        // Reload trips to get updated data
        if (loadedTabs.has('trips')) {
          await loadTripsData()
        }
        setShowEditTripModal(false)
        setEditingTrip(null)
      } else {
        setShowEditTripModal(false)
        setEditingTrip(null)
      }
    } catch (error) {
      console.error('Failed to update trip:', error)
      alert('Failed to update trip. Please try again.')
    } finally {
      setUpdatingTrip(false)
    }
  }
  
  const handleRemoveTransactionFromTrip = (tripId: string, transactionId: number, merchant: string) => {
    setTransactionToRemove({ tripId, transactionId, merchant })
    setShowRemoveConfirmModal(true)
  }
  
  const confirmRemoveTransaction = async () => {
    if (!transactionToRemove) return
    
    setRemovingTransaction(true)
    try {
      await api.removeTransactionFromTrip(transactionToRemove.tripId, transactionToRemove.transactionId)
      
      // Remove from local state
      if (tripTransactions[transactionToRemove.tripId]) {
        setTripTransactions({
          ...tripTransactions,
          [transactionToRemove.tripId]: tripTransactions[transactionToRemove.tripId].filter((t: any) => t.id !== transactionToRemove.transactionId)
        })
      }
      
      // Reload trips to update totals
      if (loadedTabs.has('trips')) {
        await loadTripsData()
      }
      
      // Close modal
      setShowRemoveConfirmModal(false)
      setTransactionToRemove(null)
    } catch (error) {
      console.error('Failed to remove transaction from trip:', error)
      alert('Failed to remove transaction from trip. Please try again.')
    } finally {
      setRemovingTransaction(false)
    }
  }
  
  const handleDeleteTrip = (trip: any) => {
    setTripToDelete(trip)
    setShowDeleteTripModal(true)
  }
  
  const confirmDeleteTrip = async () => {
    if (!tripToDelete) return
    
    setDeletingTrip(true)
    try {
      await api.deleteTrip(tripToDelete.id)
      
      // Reload data to refresh trips and show unlinked transactions in travel detection
      if (loadedTabs.has('trips')) {
        await loadTripsData()
      }
      
      // Clear expanded trip if it was the deleted one
      if (expandedTripId === tripToDelete.id) {
        setExpandedTripId(null)
        setTripTransactions({ ...tripTransactions, [tripToDelete.id]: undefined })
      }
      
      // Close modal
      setShowDeleteTripModal(false)
      setTripToDelete(null)
    } catch (error) {
      console.error('Failed to delete trip:', error)
      alert('Failed to delete trip. Please try again.')
    } finally {
      setDeletingTrip(false)
    }
  }
  
  const handleConfirmTrip = async () => {
    // If existing trip is selected, just add transaction to it
    if (selectedExistingTripId) {
      setConfirmingTrip(true)
      try {
        await api.confirmTrip({
          transaction_ids: [selectedTravelTransaction.id],
          existing_trip_id: selectedExistingTripId
        })
        
        // Remove from travel transactions list
        setTravelTransactions(travelTransactions.filter(t => t.id !== selectedTravelTransaction.id))
        setShowTripModal(false)
        setSelectedTravelTransaction(null)
        setSelectedExistingTripId('')
        setExistingTrips([])
        
        // Clear cached trip transactions so they reload with the new transaction
        if (selectedExistingTripId) {
          const { [selectedExistingTripId]: _cleared, ...remainingTripTransactions } = tripTransactions
          setTripTransactions(remainingTripTransactions)
        }
        
        // Reload data to show updated trip
        if (loadedTabs.has('trips')) {
          await loadTripsData()
        }
      } catch (error: any) {
        console.error('Failed to add transaction to trip:', error)
        alert(error.message || 'Failed to add transaction to trip')
      } finally {
        setConfirmingTrip(false)
      }
      return
    }
    
    // Otherwise, create new trip
    if (!selectedTravelTransaction || !tripDates.start || !tripDates.end || !tripLocation) {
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
        transaction_ids: [selectedTravelTransaction.id] // Include the travel category transaction
      })
      
      // Remove from travel transactions list
      setTravelTransactions(travelTransactions.filter(t => t.id !== selectedTravelTransaction.id))
      setShowTripModal(false)
      setSelectedTravelTransaction(null)
      setSelectedExistingTripId('')
      setExistingTrips([])
      
      // Reload data to show updated trip
      if (loadedTabs.has('trips')) {
        await loadTripsData()
      }
    } catch (error: any) {
      console.error('Failed to confirm trip:', error)
      alert(error.message || 'Failed to create trip')
    } finally {
      setConfirmingTrip(false)
    }
  }
  
  const loadCategoryBreakdown = async () => {
    try {
      const data = await api.getCategoryBreakdown(
        dateRange.start,
        dateRange.end,
        selectedAccount || undefined
      )
      setCategoryBreakdown(data)
    } catch (error) {
      console.error('Failed to load category breakdown:', error)
    }
  }

  const loadMerchantExpenses = useCallback(async () => {
    if (!merchantName.trim()) {
      setMerchantExpenses([])
      return
    }
    
    try {
      // Get all transactions for the merchant (and category if selected)
      // Case-insensitive, backend handles ilike
      // Use the expenses section time period to determine date range
      const months = getMonthsForPeriod(expensesTimePeriod)
      const endDate = new Date()
      const startDate = new Date()
      
      if (expensesTimePeriod === 'YTD') {
        // Year to date - from January 1st of current year
        startDate.setFullYear(endDate.getFullYear(), 0, 1)
        startDate.setHours(0, 0, 0, 0)
      } else if (expensesTimePeriod === 'ALL') {
        // All time - use a very old date (20 years ago to ensure we get everything)
        startDate.setFullYear(endDate.getFullYear() - 20, 0, 1)
        startDate.setHours(0, 0, 0, 0)
      } else {
        // 3M, 12M - For "last N months", we want exactly N calendar months including the current month
        // Example: If today is Jan 15 and months=3, we want Nov, Dec, Jan (3 months)
        // Start from the 1st of the month that is (months-1) months ago
        startDate.setMonth(endDate.getMonth() - (months - 1))
        startDate.setDate(1) // Set to 1st of that month
        startDate.setHours(0, 0, 0, 0)
      }
      
      console.log('Loading merchant expenses:', {
        merchant: merchantName.trim(),
        expensesTimePeriod,
        from_date: startDate.toISOString().split('T')[0],
        to_date: endDate.toISOString().split('T')[0]
      })
      
      const transactions = await api.getTransactions({
        merchant: merchantName.trim(),
        // When merchant is used, category should be "Overall" (enforced by UI)
        from_date: startDate.toISOString().split('T')[0],
        to_date: endDate.toISOString().split('T')[0],
        all: true // Get all transactions without pagination
      })
      
      console.log('Loaded transactions:', transactions.length, 'for merchant:', merchantName.trim())
      
      // Group by month and calculate totals (using effective transaction date)
      const monthlyData: { [key: string]: number } = {}
      transactions.forEach((txn: any) => {
        if (txn.amount < 0) { // Only expenses
          // Use authorized date (pending_at) if available, fallback to posted_at
          const effectiveDate = txn.pending_at || txn.posted_at
          if (effectiveDate) {
            const date = new Date(effectiveDate)
            const monthKey = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
            monthlyData[monthKey] = (monthlyData[monthKey] || 0) + Math.abs(parseFloat(txn.amount || 0))
          }
        }
      })
      
      // Convert to array format matching monthlyExpenses structure
      const merchantExpensesArray = Object.keys(monthlyData).map(month => ({
        month: month,
        total: monthlyData[month]
      }))
      
      setMerchantExpenses(merchantExpensesArray)
    } catch (error) {
      console.error('Failed to load merchant expenses:', error)
      setMerchantExpenses([])
    }
  }, [merchantName, expensesTimePeriod])

  // Load initial cashflow data on mount
  useEffect(() => {
    loadCashflowData()
  }, [])

  useEffect(() => {
    if (!loading) {
      loadCategoryBreakdown()
    }
  }, [selectedAccount, dateRange])
  
  // Reload cashflow data when time period changes
  useEffect(() => {
    // Only reload if cashflow tab is already loaded and active
    if (loadedTabs.has('cashflow') && activeTab === 'cashflow') {
      // Clear the loaded flag so it reloads with new time period
      setLoadedTabs(prev => {
        const newSet = new Set(prev)
        newSet.delete('cashflow')
        return newSet
      })
      
      // Reload with each section's time period - don't show loading state for smooth transition
      const balanceMonths = getMonthsForPeriod(balanceTimePeriod)
      const expenseMonths = getMonthsForPeriod(expensesTimePeriod)
      
      // Use a flag to prevent race conditions
      let cancelled = false
      
      const loadData = async () => {
        try {
          const [accountsData, balancesData, expensesData, categoryData] = await Promise.all([
            api.getAccounts(),
            api.getMonthlyBalances(balanceMonths),
            api.getMonthlyExpenses(expenseMonths),
            api.getCategoryBreakdown(
              dateRange.start,
              dateRange.end,
              selectedAccount || undefined
            ).catch(() => null)
          ])
          
          if (cancelled) return
          
          setAccounts(accountsData.filter((a: any) => a.type === 'credit' || a.type === 'depository'))
          setMonthlyBalances(balancesData)
          setMonthlyExpenses(expensesData)
          if (categoryData) {
            setCategoryBreakdown(categoryData)
          }
          setLoadedTabs(prev => new Set([...prev, 'cashflow']))
          
          // Also reload merchant expenses if merchant filter is active
          if (merchantName.trim()) {
            loadMerchantExpenses()
          }
        } catch (error) {
          if (!cancelled) {
            console.error('Failed to reload cashflow data:', error)
          }
        }
      }
      
      loadData()
      
      // Cleanup function to cancel if component unmounts or effect re-runs
      return () => {
        cancelled = true
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [balanceTimePeriod, expensesTimePeriod])

  useEffect(() => {
    if (merchantName.trim()) {
      // Debounce merchant search - wait 500ms after user stops typing
      const timer = setTimeout(() => {
        loadMerchantExpenses()
      }, 500)
      return () => clearTimeout(timer)
    } else {
      setMerchantExpenses([])
    }
  }, [merchantName, loadMerchantExpenses])
  
  // Reload merchant expenses when expenses time period changes (if merchant filter is active)
  useEffect(() => {
    if (merchantName.trim() && loadedTabs.has('cashflow')) {
      loadMerchantExpenses()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expensesTimePeriod])

  const handleCategoryClick = async (categoryName: string) => {
    setSelectedCategory(categoryName)
    setLoadingTransactions(true)
    try {
      const transactions = await api.getTransactions({
        category: categoryName,
        from_date: dateRange.start,
        to_date: dateRange.end,
        limit: 1000
      })
      setCategoryTransactions(transactions)
    } catch (error) {
      console.error('Failed to load category transactions:', error)
    } finally {
      setLoadingTransactions(false)
    }
  }

  const closeModal = () => {
    setSelectedCategory(null)
    setCategoryTransactions([])
  }

  const handleBarClick = async (data: any, category?: string) => {
    if (!data || !data.monthSort) return

    const title = merchantName.trim()
      ? merchantName.trim()
      : category || (!allExpenses && selectedExpenseCategories.length ? selectedExpenseCategories.join(', ') : 'Expenses')
    setMonthModalTitle(title)
    setSelectedMonth(data.monthSort)
    setLoadingMonthTransactions(true)
    setMonthTransactions([])
    
    try {
      // Parse the month to get start and end dates
      const [year, month] = data.monthSort.split('-')
      const startDate = new Date(parseInt(year), parseInt(month) - 1, 1).toISOString().split('T')[0]
      const endDate = new Date(parseInt(year), parseInt(month), 0).toISOString().split('T')[0]
      
      // Apply filter based on what's selected (merchant or category, not both)
      const transactions = await api.getTransactions({
        category: merchantName.trim() ? undefined : category,
        merchant: merchantName.trim() || undefined,
        from_date: startDate,
        to_date: endDate,
        limit: 1000
      })
      // Expenses trend shows only expenses; filter out income (positive amounts)
      let expensesOnly = (transactions as any[]).filter((txn: any) => parseFloat(txn.amount) < 0)
      if (!merchantName.trim() && !category && !allExpenses && selectedExpenseCategories.length) {
        expensesOnly = expensesOnly.filter((txn: any) => selectedExpenseCategories.includes(txn.category))
      }
      setMonthTransactions(expensesOnly)
    } catch (error) {
      console.error('Failed to load month transactions:', error)
    } finally {
      setLoadingMonthTransactions(false)
    }
  }

  const closeMonthModal = () => {
    setSelectedMonth(null)
    setMonthTransactions([])
  }

  // Prepare monthly balance data (memoized) - MUST be before any conditional returns
  const balanceChartData = useMemo(() => {
    return monthlyBalances.map((item: any) => ({
      month: item.month,
      balance: parseFloat(item.balance)
    }))
  }, [monthlyBalances])

  // Prepare category data with percentages
  const categoryData = useMemo(() => {
    return categoryBreakdown?.categories.map((cat: any) => ({
      name: cat.category,
      value: parseFloat(cat.amount),
      count: cat.transaction_count,
      percentage: cat.percentage
    })) || []
  }, [categoryBreakdown])

  // Colors for charts
  const COLORS = ['#0088FE', '#00C49F', '#FFBB28', '#FF8042', '#8884D8', '#82ca9d', '#ffc658', '#ff7c7c']
  
  const CATEGORY_COLORS = ['#2563eb', '#059669', '#d97706', '#dc2626', '#7c3aed', '#0891b2', '#db2777', '#4f46e5', '#65a30d', '#ea580c', '#0f766e', '#9333ea']

  // Categories that appear on the expenses trend, largest first
  const expenseCategoryList = useMemo(() => {
    const totals = new Map<string, number>()
    monthlyExpenses.forEach((item: any) => {
      Object.keys(item).forEach((key) => {
        if (key === 'month') return
        totals.set(key, (totals.get(key) || 0) + (parseFloat(item[key]) || 0))
      })
    })
    return [...totals.entries()].sort((a, b) => b[1] - a[1]).map(([name]) => name)
  }, [monthlyExpenses])

  const toggleAllExpenses = () => {
    setMerchantName('')
    setMerchantExpenses([])
    if (allExpenses) {
      setAllExpenses(false)
      setSelectedExpenseCategories([])
    } else {
      setAllExpenses(true)
      setSelectedExpenseCategories(expenseCategoryList)
    }
  }

  const toggleExpenseCategory = (name: string) => {
    setMerchantName('')
    setMerchantExpenses([])
    const base = allExpenses ? expenseCategoryList : selectedExpenseCategories
    const next = base.includes(name) ? base.filter((item) => item !== name) : [...base, name]
    const ordered = expenseCategoryList.filter((item) => next.includes(item))
    setAllExpenses(expenseCategoryList.length > 0 && ordered.length === expenseCategoryList.length)
    setSelectedExpenseCategories(ordered)
  }

  const showCategoryStack = !allExpenses && selectedExpenseCategories.length > 0 && !merchantName.trim()
  
  // Prepare expenses chart data with formatted months for selected category and/or merchant (memoized)
  const expensesChartData = useMemo(() => {
    // If merchant name is provided, use merchant expenses data (which already includes category filter if selected)
    if (merchantName.trim()) {
      // Merge merchant data with all months from monthlyExpenses to ensure we have all months
      const monthMap = new Map<string, number>()
      merchantExpenses.forEach((item: any) => {
        monthMap.set(item.month, item.total)
      })
      
      return monthlyExpenses.map((item: any) => {
        const [year, month] = item.month.split('-')
        const monthNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        const monthName = monthNames[parseInt(month) - 1]
        const formattedMonth = `${monthName} ${year}`
        
        return {
          month: formattedMonth,
          monthSort: item.month,
          expenses: monthMap.get(item.month) || 0
        }
      }).sort((a: any, b: any) => a.monthSort.localeCompare(b.monthSort))
    }
    
    // Otherwise, use category-based expenses (no merchant filter)
    return monthlyExpenses.map((item: any) => {
      const [year, month] = item.month.split('-')
      const monthNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
      const monthName = monthNames[parseInt(month) - 1]
      const formattedMonth = `${monthName} ${year}`

      const point: any = {
        month: formattedMonth,
        monthSort: item.month,
      }
      if (allExpenses) {
        point.expenses = Object.keys(item).reduce((sum, key) => {
          if (key === 'month' || item[key] == null) return sum
          return sum + (parseFloat(item[key]) || 0)
        }, 0)
      } else if (selectedExpenseCategories.length === 0) {
        point.expenses = 0
      } else {
        let total = 0
        selectedExpenseCategories.forEach((category) => {
          const value = parseFloat(item[category]) || 0
          point[category] = value
          total += value
        })
        point.expenses = total
      }
      return point
    }).sort((a: any, b: any) => a.monthSort.localeCompare(b.monthSort))
  }, [monthlyExpenses, merchantName, merchantExpenses, selectedExpenseCategories, allExpenses])
  
  // Calculate Y-axis domain with nice round numbers based on filtered data
  const expensesYAxisDomain = useMemo((): [number | string, number | string] => {
    if (!expensesChartData || expensesChartData.length === 0) {
      return [0, 'auto']
    }
    
    const maxExpense = Math.max(...expensesChartData.map((d: any) => d.expenses || 0))
    const minExpense = Math.min(...expensesChartData.map((d: any) => d.expenses || 0))
    
    // If all values are zero or very small, use a default scale
    if (maxExpense <= 0) {
      return [0, 1000]
    }
    
    // Function to round up to a nice number
    const roundToNiceNumber = (value: number): number => {
      const magnitude = Math.pow(10, Math.floor(Math.log10(value)))
      const normalized = value / magnitude
      
      // Round up to 1, 2, 5, or 10 times the magnitude
      let niceValue
      if (normalized <= 1) {
        niceValue = 1
      } else if (normalized <= 2) {
        niceValue = 2
      } else if (normalized <= 5) {
        niceValue = 5
      } else {
        niceValue = 10
      }
      
      return niceValue * magnitude
    }
    
    // Calculate nice max value with some padding
    const paddedMax = maxExpense * 1.15 // 15% padding
    const niceMax = roundToNiceNumber(paddedMax)
    
    // Ensure minimum is 0 for expenses (or handle negative if needed)
    const niceMin = minExpense < 0 ? Math.floor(minExpense / 1000) * 1000 : 0
    
    return [niceMin, niceMax]
  }, [expensesChartData])
  
  // Calculate appropriate tick formatter based on the scale
  const expensesYAxisTickFormatter = useMemo(() => {
    if (!expensesChartData || expensesChartData.length === 0) {
      return (value: number) => `$${value / 1000}k`
    }
    
    const maxExpense = Math.max(...expensesChartData.map((d: any) => d.expenses || 0))
    
    // Use different formatting based on the scale
    if (maxExpense >= 1000000) {
      // Millions
      return (value: number) => `$${(value / 1000000).toFixed(1)}M`
    } else if (maxExpense >= 10000) {
      // Thousands with k
      return (value: number) => value === 0 ? '$0' : `$${Math.round(value / 1000)}k`
    } else if (maxExpense >= 1000) {
      // Thousands with decimal
      return (value: number) => `$${(value / 1000).toFixed(1)}k`
    } else {
      // Small values, show as-is
      return (value: number) => `$${Math.round(value)}`
    }
  }, [expensesChartData])

  // Show loading only for initial cashflow load - AFTER all hooks
  if (loading && !loadedTabs.has('cashflow')) {
    return <div>Loading insights...</div>
  }

  const tabClass = (tab: string) =>
    `min-w-0 flex-1 py-3 px-1 text-center text-xs font-medium transition-colors rounded-t-lg sm:flex-none sm:px-4 sm:text-sm ${
      activeTab === tab
        ? 'bg-white border border-b-0 border-gray-200 text-blue-600 -mb-px'
        : 'text-gray-500 hover:text-gray-700 border border-transparent'
    }`

  return (
    <div>
      <div className="sticky top-28 md:top-16 z-10 -mx-0 border-b border-gray-200 bg-gray-50 pb-0 pt-0 mb-6">
        <header className="pb-4">
          <h1 className="text-2xl font-bold text-gray-900">Insights</h1>
          <p className="text-sm text-gray-500 mt-1">Cashflow, trips, subscriptions, and spending by category</p>
        </header>
        <nav className="flex gap-0 border-b-0 -mb-px">
        {(['cashflow', 'trips', 'subscriptions', 'categories'] as const).map((tab) => (
          <button
            key={tab}
            onClick={() => handleTabChange(tab)}
            className={tabClass(tab)}
          >
            {tab === 'cashflow' && 'Cashflow'}
            {tab === 'trips' && 'Trips'}
            {tab === 'subscriptions' && 'Subscriptions'}
            {tab === 'categories' && 'Categories'}
          </button>
        ))}
        </nav>
      </div>
      
      {/* Trip Creation Modal */}
      {showTripModal && selectedTravelTransaction && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg p-6 max-w-md w-full mx-4 max-h-[90vh] overflow-y-auto">
            <h3 className="text-xl font-bold mb-4">Track Trip Expense</h3>
            <p className="text-sm text-gray-600 mb-4">
              Transaction: <strong>{selectedTravelTransaction.merchant}</strong> ({formatCurrency(selectedTravelTransaction.amount)})
            </p>
            
            <div className="space-y-4">
              {/* Option to add to existing trip */}
              {existingTrips.length > 0 && (
                <div>
                  <label className="block text-sm font-medium mb-2">Add to Existing Trip (Optional)</label>
                  <select
                    value={selectedExistingTripId}
                    onChange={(e) => {
                      setSelectedExistingTripId(e.target.value)
                      if (e.target.value) {
                        // Clear new trip fields when selecting existing trip
                        setTripName('')
                        setTripLocation('')
                        setTripDates({ start: '', end: '' })
                      }
                    }}
                    className="w-full px-3 py-2 border rounded-lg"
                  >
                    <option value="">Create New Trip</option>
                    {[...existingTrips]
                      .sort((a, b) => new Date(b.start_date).getTime() - new Date(a.start_date).getTime())
                      .map((trip) => (
                        <option key={trip.id} value={trip.id}>
                          {trip.name || `Trip to ${trip.location}`} - {formatDate(trip.start_date)} to {formatDate(trip.end_date)}
                        </option>
                      ))}
                  </select>
                  <p className="text-xs text-gray-500 mt-1">Select an existing trip to add this transaction to, or create a new trip below</p>
                </div>
              )}
              
              {loadingExistingTrips && (
                <p className="text-sm text-gray-500">Loading existing trips...</p>
              )}
              
              {/* New trip fields - only show if no existing trip is selected */}
              {!selectedExistingTripId && (
                <>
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
                </>
              )}
            </div>
            
            <div className="flex gap-3 mt-6">
              <button
                onClick={() => {
                  setShowTripModal(false)
                  setSelectedTravelTransaction(null)
                  setSelectedExistingTripId('')
                  setExistingTrips([])
                }}
                className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmTrip}
                disabled={
                  confirmingTrip || 
                  (!selectedExistingTripId && (!tripDates.start || !tripDates.end || !tripLocation))
                }
                className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
              >
                {confirmingTrip 
                  ? (selectedExistingTripId ? 'Adding...' : 'Creating...') 
                  : (selectedExistingTripId ? 'Add to Trip' : 'Create Trip')
                }
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Edit Trip Modal */}
      {showEditTripModal && editingTrip && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg p-6 max-w-md w-full mx-4">
            <h3 className="text-xl font-bold mb-4">Edit Trip Details</h3>
            
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-1">Trip Label (Optional)</label>
                <input
                  type="text"
                  value={editTripName}
                  onChange={(e) => setEditTripName(e.target.value)}
                  placeholder="e.g., Summer Vacation, Business Trip"
                  className="w-full px-3 py-2 border rounded-lg"
                />
                <p className="text-xs text-gray-500 mt-1">Give your trip a name to easily identify it</p>
              </div>
              
              <div>
                <label className="block text-sm font-medium mb-1">Trip Location *</label>
                <input
                  type="text"
                  value={editTripLocation}
                  onChange={(e) => setEditTripLocation(e.target.value)}
                  placeholder="e.g., California, New York, NY, Hawaii, Paris, France"
                  className="w-full px-3 py-2 border rounded-lg"
                />
                <p className="text-xs text-gray-500 mt-1">Where did you travel? (city, state, country, etc.)</p>
              </div>
              
              <div>
                <label className="block text-sm font-medium mb-1">Trip Start Date *</label>
                <input
                  type="date"
                  value={editTripDates.start}
                  onChange={(e) => setEditTripDates({ ...editTripDates, start: e.target.value })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
              
              <div>
                <label className="block text-sm font-medium mb-1">Trip End Date *</label>
                <input
                  type="date"
                  value={editTripDates.end}
                  onChange={(e) => setEditTripDates({ ...editTripDates, end: e.target.value })}
                  className="w-full px-3 py-2 border rounded-lg"
                />
              </div>
            </div>
            
            <div className="flex gap-3 mt-6">
              <button
                onClick={() => {
                  setShowEditTripModal(false)
                  setEditingTrip(null)
                }}
                className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50"
              >
                Cancel
              </button>
              <button
                onClick={handleUpdateTrip}
                disabled={updatingTrip || !editTripDates.start || !editTripDates.end || !editTripLocation}
                className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
              >
                {updatingTrip ? 'Updating...' : 'Update Trip'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Tab Content */}
      {activeTab === 'cashflow' && (
        <div className="space-y-8">
          {/* Money flow (Sankey) */}
          {categoryBreakdown && (
            <div className="card">
                <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-3">Money flow</h2>
                <div className="flex flex-wrap items-end gap-4 mb-4 pb-4 border-b border-gray-100">
                  <div className="min-w-[140px]">
                    <label className="block text-xs font-medium text-gray-500 mb-1">Account</label>
                    <select
                      value={selectedAccount}
                      onChange={(e) => setSelectedAccount(e.target.value)}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white"
                    >
                      <option value="">All accounts</option>
                      {accounts.map((acc) => (
                        <option key={acc.id} value={acc.id}>{acc.name} (...{acc.mask})</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">From</label>
                    <input
                      type="date"
                      value={dateRange.start}
                      onChange={(e) => setDateRange({ ...dateRange, start: e.target.value })}
                      className="px-3 py-2 border border-gray-300 rounded-lg text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-500 mb-1">To</label>
                    <input
                      type="date"
                      value={dateRange.end}
                      onChange={(e) => setDateRange({ ...dateRange, end: e.target.value })}
                      className="px-3 py-2 border border-gray-300 rounded-lg text-sm"
                    />
                  </div>
                </div>
                <SankeyDiagram
                  income={parseFloat(categoryBreakdown.total_income)}
                  expenses={categoryBreakdown.categories.map((cat: any) => ({
                    category: cat.category,
                    amount: parseFloat(cat.amount)
                  }))}
                />
                <div className="mt-4 grid grid-cols-2 gap-4 pt-4 border-t border-gray-100">
                  <div>
                    <p className="text-xs text-gray-500">Income</p>
                    <p className="text-xl font-bold text-green-600">{formatCurrency(parseFloat(categoryBreakdown.total_income))}</p>
                  </div>
                  <div>
                    <p className="text-xs text-gray-500">Expenses</p>
                    <p className="text-xl font-bold text-red-600">{formatCurrency(parseFloat(categoryBreakdown.total_expenses))}</p>
                  </div>
                </div>
              </div>
            )}

          {/* Balance trend */}
          <div className="card">
            <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-3">Balance trend</h2>
            <div className="flex flex-wrap items-end gap-4 mb-4 pb-4 border-b border-gray-100">
              <div className="min-w-[140px]">
                <label className="block text-xs font-medium text-gray-500 mb-1">Time period</label>
                <select
                  value={balanceTimePeriod}
                  onChange={(e) => setBalanceTimePeriod(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white"
                >
                  <option value="3M">3 months</option>
                  <option value="12M">12 months</option>
                  <option value="YTD">YTD</option>
                  <option value="ALL">All time</option>
                </select>
              </div>
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={balanceChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                  <YAxis
                    tick={{ fontSize: 11 }}
                    width={52}
                    tickFormatter={(value) => {
                      const amount = Number(value)
                      const absolute = Math.abs(amount)
                      if (absolute >= 1000000) {
                        const millions = amount / 1000000
                        return `$${Math.abs(millions) >= 10 ? Math.round(millions) : millions.toFixed(1)}M`
                      }
                      if (absolute >= 1000) return `$${Math.round(amount / 1000)}k`
                      return `$${Math.round(amount)}`
                    }}
                  />
                  <Tooltip formatter={(value) => formatCurrency(value as number)} />
                  <Legend />
                  <Line type="monotone" dataKey="balance" stroke="#0088FE" strokeWidth={2} name="Total Balance" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Expenses trend */}
          <div className="card">
            <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-3">Expenses trend</h2>
            <div className="flex flex-wrap items-end gap-4 mb-4 pb-4 border-b border-gray-100">
              <div className="min-w-[120px]">
                <label className="block text-xs font-medium text-gray-500 mb-1">Time period</label>
                <select
                  value={expensesTimePeriod}
                  onChange={(e) => setExpensesTimePeriod(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white"
                >
                  <option value="3M">3 months</option>
                  <option value="12M">12 months</option>
                  <option value="YTD">YTD</option>
                  <option value="ALL">All time</option>
                </select>
              </div>
              <div className="min-w-[180px]">
                <label className="block text-xs font-medium text-gray-500 mb-1">Categories</label>
                <div className="relative z-30" ref={categoryMenuRef}>
                  <button
                    type="button"
                    className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-gray-300 bg-white px-3 py-2 text-left text-sm"
                    onClick={() => setCategoryMenuOpen((open) => !open)}
                  >
                    <span>{allExpenses ? 'All expenses' : selectedExpenseCategories.length === 0 ? 'None' : `${selectedExpenseCategories.length} selected`}</span>
                    <span className="text-gray-400">▾</span>
                  </button>
                  {categoryMenuOpen && (
                    <div className="absolute z-20 mt-1 max-h-72 w-64 overflow-y-auto rounded-lg border border-gray-200 bg-white p-2 shadow-lg">
                      <label className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-gray-50">
                        <input
                          type="checkbox"
                          checked={allExpenses}
                          onChange={toggleAllExpenses}
                        />
                        <span>All expenses</span>
                      </label>
                      {expenseCategoryList.map((cat, index) => (
                        <label key={cat} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-gray-50">
                          <input
                            type="checkbox"
                            checked={allExpenses || selectedExpenseCategories.includes(cat)}
                            onChange={() => toggleExpenseCategory(cat)}
                          />
                          <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: CATEGORY_COLORS[index % CATEGORY_COLORS.length] }} />
                          <span>{cat}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              </div>
              <div className="min-w-[180px] flex-1">
                <label className="block text-xs font-medium text-gray-500 mb-1">Merchant</label>
                <div className="flex gap-1">
                  <input
                    type="text"
                    placeholder="Filter by merchant"
                    value={merchantName}
                    onChange={(e) => {
                      setMerchantName(e.target.value)
                    }}
                    className="flex-1 min-w-0 px-3 py-2 border border-gray-300 rounded-lg text-sm"
                  />
                  {merchantName.trim() && (
                    <button type="button" onClick={() => { setMerchantName(''); setMerchantExpenses([]) }} className="px-2 py-2 text-gray-500 hover:text-gray-700" title="Clear">✕</button>
                  )}
                </div>
              </div>
            </div>
            {showCategoryStack && (
              <div className="mb-4 flex flex-wrap gap-2">
                {selectedExpenseCategories.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => toggleExpenseCategory(cat)}
                    className="rounded-full border border-gray-200 bg-gray-50 px-3 py-1 text-sm text-gray-800"
                  >
                    {cat} <span className="text-gray-400">✕</span>
                  </button>
                ))}
              </div>
            )}
            <div className={showCategoryStack && selectedExpenseCategories.length > 1 ? 'h-96' : 'h-80'}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart 
                  data={expensesChartData} 
                  margin={{ top: 10, right: 20, left: 0, bottom: 5 }}
                >
                  <defs>
                    <linearGradient id="expenseGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#3b82f6" stopOpacity={0.9} />
                      <stop offset="100%" stopColor="#2563eb" stopOpacity={0.7} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" opacity={0.5} />
                  <XAxis 
                    dataKey="month" 
                    stroke="#6b7280"
                    fontSize={12}
                    tickLine={false}
                    axisLine={{ stroke: '#d1d5db' }}
                  />
                  <YAxis 
                    stroke="#6b7280"
                    fontSize={12}
                    tickLine={false}
                    axisLine={{ stroke: '#d1d5db' }}
                    tickFormatter={expensesYAxisTickFormatter}
                    domain={expensesYAxisDomain}
                    allowDecimals={false}
                  />
                  <Tooltip content={<ExpensesTrendTooltip />} />
                  {showCategoryStack && selectedExpenseCategories.length > 1 && <Legend />}
                  {showCategoryStack ? (
                    selectedExpenseCategories.map((cat, index) => (
                      <Bar
                        key={cat}
                        dataKey={cat}
                        stackId="selected"
                        fill={CATEGORY_COLORS[expenseCategoryList.indexOf(cat) % CATEGORY_COLORS.length]}
                        name={cat}
                        radius={index === selectedExpenseCategories.length - 1 ? [8, 8, 0, 0] : [0, 0, 0, 0]}
                        onClick={(data) => handleBarClick(data, cat)}
                        style={{ cursor: 'pointer' }}
                      />
                    ))
                  ) : (
                    <Bar
                      dataKey="expenses"
                      fill="url(#expenseGradient)"
                      name={merchantName.trim() || 'Expenses'}
                      radius={[8, 8, 0, 0]}
                      onClick={(data: any) => handleBarClick(data)}
                      style={{ cursor: 'pointer' }}
                    />
                  )}
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'trips' && (
        <div className="space-y-6">
          {loadingTabs.trips && (
            <div className="text-center py-12 text-gray-500">Loading trips...</div>
          )}
          {!loadingTabs.trips && (
            <>
          {trips.length > 0 && (
            <div className="card">
              <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-4">Tracked trips</h2>
          <div className="space-y-3">
            {trips.map((trip) => {
              const isExpanded = expandedTripId === trip.id
              const transactions = tripTransactions[trip.id] || []
              const isLoading = loadingTripTransactions[trip.id]
              
              return (
                <div key={trip.id} className="bg-gray-50 rounded-lg border border-gray-200">
                  <div className="p-4">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                      <div 
                        className="min-w-0 flex-1 cursor-pointer hover:bg-gray-100 transition-colors rounded p-2 -m-2"
                        onClick={() => handleToggleTrip(trip.id)}
                      >
                        <div className="flex items-start gap-2">
                          <span className="text-lg">{isExpanded ? '▼' : '▶'}</span>
                          <div className="min-w-0">
                            <p className="font-semibold text-lg break-words">
                              ✈️ {trip.name || `Trip to ${trip.location}`}
                            </p>
                            <p className="text-sm text-gray-600 break-words">
                              {trip.name && <span className="font-medium">{trip.location}</span>}
                              {trip.name && <span className="text-gray-500"> • </span>}
                              {formatDate(trip.start_date)} - {formatDate(trip.end_date)} • 
                              {' '}{trip.transaction_count} transactions
                            </p>
                          </div>
                        </div>
                      </div>
                      <div className="flex items-center justify-between gap-3 sm:justify-end sm:gap-4">
                        <div className="text-right">
                          <p className="text-xl font-bold text-red-600">
                            {formatCurrency(trip.total_amount)}
                          </p>
                          <p className="text-xs text-gray-500">Total Expenses</p>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              handleEditTrip(trip)
                            }}
                            className="px-3 py-1.5 text-sm font-medium text-blue-600 hover:text-blue-700 hover:bg-blue-50 rounded-md transition-colors"
                          >
                            Edit
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              handleDeleteTrip(trip)
                            }}
                            className="px-3 py-1.5 text-sm font-medium text-red-600 hover:text-red-700 hover:bg-red-50 rounded-md transition-colors"
                          >
                            Delete
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                  
                  {/* Expanded transactions */}
                  {isExpanded && (
                    <div className="border-t border-gray-200 p-4 bg-white">
                      {isLoading ? (
                        <p className="text-sm text-gray-500 text-center py-4">Loading transactions...</p>
                      ) : transactions.length > 0 ? (
                        <div className="space-y-2">
                          <p className="text-sm font-medium text-gray-700 mb-3">
                            Transactions ({transactions.length})
                          </p>
                          {transactions.map((txn) => (
                            <div key={txn.id} className="flex items-center justify-between py-2 px-2 border-b border-gray-100 last:border-b-0 hover:bg-gray-200 hover:border-gray-400 rounded transition-colors cursor-pointer">
                              <div className="flex-1">
                                <div className="flex items-center gap-2 mb-1">
                                  <p className="font-medium text-sm">
                                    {txn.merchant_normalized || txn.merchant || 'Unknown'}
                                  </p>
                                  {txn.is_online !== null && txn.is_online !== undefined && (
                                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                                      txn.is_online 
                                        ? 'bg-blue-100 text-blue-700' 
                                        : 'bg-green-100 text-green-700'
                                    }`}>
                                      {txn.is_online ? '🌐' : '🏪'}
                                    </span>
                                  )}
                                  {(txn.city || txn.state || txn.country) && (
                                    <span className="text-xs px-2 py-0.5 rounded-full bg-gray-100 text-gray-700 font-medium">
                                      📍 {[txn.city, txn.state, txn.country].filter(Boolean).join(', ')}
                                    </span>
                                  )}
                                </div>
                                <p className="text-xs text-gray-500">
                                  {/* Use authorized date (pending_at) if available, fallback to posted_at */}
                                  {txn.pending_at ? formatDate(txn.pending_at) : (txn.posted_at ? formatDate(txn.posted_at) : 'No date')}
                                  {txn.is_pending && (
                                    <span className="ml-2 text-xs px-2 py-0.5 rounded-full bg-yellow-100 text-yellow-700 font-medium">
                                      Pending
                                    </span>
                                  )}
                                  {txn.category && ` • ${txn.category}`}
                                </p>
                              </div>
                              <div className="flex items-center gap-3">
                                <div className="text-right">
                                  <p className={`text-sm font-semibold ${
                                    txn.amount >= 0 ? 'text-green-600' : 'text-red-600'
                                  }`}>
                                    {formatCurrency(txn.amount)}
                                  </p>
                                </div>
                                <button
                                  onClick={() => handleRemoveTransactionFromTrip(trip.id, txn.id, txn.merchant_normalized || txn.merchant || 'Unknown')}
                                  className="px-2 py-1 text-xs font-medium text-red-600 hover:text-white hover:bg-red-600 border border-red-300 hover:border-red-600 rounded transition-colors"
                                  title="Remove from trip"
                                >
                                  Remove
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="text-sm text-gray-500 text-center py-4">No transactions found</p>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}

          {travelTransactions.filter(t => !dismissedTravelTransactions.has(t.id)).length > 0 && (
            <div className="card bg-blue-50/50 border-blue-200">
              <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-4">Travel expenses detected</h2>
              <p className="text-sm text-gray-700 mb-4">
                We found travel-related transactions. Would you like to track these as trip expenses?
                You can also dismiss them and track later from the Activity page.
              </p>
              <div className="space-y-3">
                {travelTransactions
                  .filter(t => !dismissedTravelTransactions.has(t.id))
                  .map((txn) => (
                  <div key={txn.id} className="bg-white p-4 rounded-lg border border-blue-200">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                      <div className="min-w-0">
                        <p className="font-semibold break-words">{txn.merchant || 'Unknown Merchant'}</p>
                        <p className="text-sm text-gray-600 break-words">
                          {txn.date && formatDate(txn.date)} • {txn.category} • {formatCurrency(txn.amount)}
                        </p>
                      </div>
                      <div className="flex gap-2">
                        <button
                          onClick={() => handleTrackTrip(txn)}
                          className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm"
                        >
                          Track as Trip
                        </button>
                        <button
                          onClick={() => handleDismissTravelTransaction(txn.id)}
                          className="px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300 text-sm"
                        >
                          Dismiss
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
            </>
          )}
        </div>
      )}

      {activeTab === 'subscriptions' && (
        <div className="space-y-6">
          {loadingTabs.subscriptions && (
            <div className="text-center py-12 text-gray-500">Loading subscriptions...</div>
          )}
          {!loadingTabs.subscriptions && (
            <>
          <div className="card">
            <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-4">Subscriptions</h2>
        {subscriptions.length === 0 ? (
          <p className="text-gray-500 text-center py-8">No subscriptions detected. Subscriptions are identified from recurring transactions with similar amounts at regular intervals.</p>
        ) : (
          <>
            <div className="mb-4">
              <p className="text-sm text-gray-600">
                Total Monthly Cost: <span className="font-bold text-lg text-red-600">
                  {formatCurrency(subscriptions.reduce((sum: number, sub: any) => sum + parseFloat(sub.monthly_cost), 0))}
                </span>
              </p>
            </div>
            <div className="space-y-3">
              {subscriptions.map((sub: any, index: number) => (
                <div 
                  key={index}
                  className="flex flex-col gap-2 p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start gap-3">
                      <div className="mt-2 h-2 w-2 shrink-0 rounded-full bg-blue-500"></div>
                      <div className="min-w-0">
                        <p className="font-semibold text-base break-words">{sub.original_merchant || sub.merchant}</p>
                        <p className="mt-1 text-sm text-gray-500 break-words">
                          <span title={sub.cadence_approximate ? 'Frequency is approximate (intervals vary by more than ±1 day)' : undefined}>
                            {sub.cadence_approximate ? '~' : ''}{sub.cadence === 'every_4_weeks' ? 'Every 4 weeks' : (sub.cadence.charAt(0).toUpperCase() + sub.cadence.slice(1).replace(/_/g, ' '))}
                          </span>
                          {sub.category && <span> · {sub.category}</span>}
                          {sub.next_expected_date && (
                            <span title={sub.cadence_approximate ? 'Approximate date (frequency is approximate)' : 'Approximate date'}> · Next: ~{formatDate(sub.next_expected_date)}</span>
                          )}
                        </p>
                      </div>
                    </div>
                  </div>
                  <div className="pl-5 text-left sm:pl-0 sm:text-right">
                    <p className="font-bold text-lg">{formatCurrency(parseFloat(sub.amount))}</p>
                    <p className="text-sm text-gray-600">/ {sub.cadence === 'monthly' ? 'month' : sub.cadence === 'weekly' ? 'week' : sub.cadence === 'bi-weekly' ? '2 weeks' : sub.cadence === 'every_4_weeks' ? '4 weeks' : sub.cadence}</p>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
          </div>
            </>
          )}
        </div>
      )}

      {activeTab === 'categories' && (
        <div className="space-y-6">
          {loadingTabs.categories && (
            <div className="text-center py-12 text-gray-500">Loading categories...</div>
          )}
          {!loadingTabs.categories && (
            <>
          <div className="card">
            <h2 className="text-sm font-semibold text-gray-700 uppercase tracking-wide mb-4">Spending by category</h2>
        <div className="space-y-2">
          {categoryData.map((cat: any, index: number) => (
            <div 
              key={index} 
              onClick={() => handleCategoryClick(cat.name)}
              className="flex items-center justify-between gap-3 p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors cursor-pointer"
            >
              <div className="flex min-w-0 items-center gap-3 flex-1">
                <div 
                  className="w-1 h-12 shrink-0 rounded-full" 
                  style={{ backgroundColor: COLORS[index % COLORS.length] }}
                />
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-base">{cat.name}</p>
                  <p className="text-sm text-gray-500">{cat.count} transactions</p>
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <div className="text-right">
                  <p className="font-bold text-lg">{formatCurrency(cat.value)}</p>
                  <p className="text-sm font-medium text-gray-600">{cat.percentage.toFixed(1)}%</p>
                </div>
                <svg className="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                </svg>
              </div>
            </div>
          ))}
        </div>
          </div>
            </>
          )}
        </div>
      )}

      {/* Month Transaction Modal */}
      {selectedMonth && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4" onClick={closeMonthModal}>
          <div className="bg-white rounded-lg max-w-4xl w-full max-h-[80vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
            {/* Modal Header */}
            <div className="p-6 border-b border-gray-200 flex items-center justify-between">
              <div>
                <h2 className="text-2xl font-bold">{monthModalTitle}</h2>
                <p className="text-sm text-gray-600 mt-1">
                  {new Date(selectedMonth + '-01').toLocaleDateString('en-US', { month: 'long', year: 'numeric' })} • {monthTransactions.length} transactions
                </p>
              </div>
              <button
                onClick={closeMonthModal}
                className="text-gray-400 hover:text-gray-600 transition-colors"
              >
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            {/* Modal Content */}
            <div className="flex-1 overflow-y-auto p-6">
              {loadingMonthTransactions ? (
                <div className="flex items-center justify-center h-32">
                  <div className="text-gray-500">Loading transactions...</div>
                </div>
              ) : (
                <div className="space-y-2">
                  {monthTransactions.map((txn: any) => (
                    <div 
                      key={txn.id} 
                      className="flex items-center justify-between p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
                    >
                      <div className="flex-1">
                        <div className="flex items-center gap-2 mb-1">
                          <p className="font-semibold">{txn.merchant_normalized || txn.merchant || 'Unknown Merchant'}</p>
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
                        <p className="text-sm text-gray-500">
                          {/* Use authorized date (pending_at) if available, fallback to posted_at */}
                          {txn.pending_at ? formatDate(txn.pending_at) : (txn.posted_at ? formatDate(txn.posted_at) : 'No date')}
                          {txn.is_pending && (
                            <span className="ml-2 text-xs px-2 py-0.5 rounded-full bg-yellow-100 text-yellow-700 font-medium">
                              Pending
                            </span>
                          )}
                          {txn.category && ` • ${txn.category}`}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className={`font-bold text-lg ${txn.amount < 0 ? 'text-red-600' : 'text-green-600'}`}>
                          {formatCurrency(Math.abs(txn.amount))}
                        </p>
                      </div>
                    </div>
                  ))}
                  {monthTransactions.length === 0 && (
                    <div className="text-center py-8 text-gray-500">
                      No transactions found for this month
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="p-4 border-t border-gray-200 bg-gray-50">
              <button
                onClick={closeMonthModal}
                className="w-full px-4 py-2 bg-gray-800 text-white rounded-lg hover:bg-gray-700 transition-colors"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Transaction Modal */}
      {selectedCategory && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4" onClick={closeModal}>
          <div className="bg-white rounded-lg max-w-4xl w-full max-h-[80vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
            {/* Modal Header */}
            <div className="p-6 border-b border-gray-200 flex items-center justify-between">
              <div>
                <h2 className="text-2xl font-bold">{selectedCategory}</h2>
                <p className="text-sm text-gray-600 mt-1">
                  {categoryTransactions.length} transactions
                </p>
              </div>
              <button
                onClick={closeModal}
                className="text-gray-400 hover:text-gray-600 transition-colors"
              >
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            {/* Modal Content */}
            <div className="flex-1 overflow-y-auto p-6">
              {loadingTransactions ? (
                <div className="flex items-center justify-center h-32">
                  <div className="text-gray-500">Loading transactions...</div>
                </div>
              ) : (
                <div className="space-y-2">
                  {categoryTransactions.map((txn: any) => (
                    <div 
                      key={txn.id} 
                      className="flex items-center justify-between p-4 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors"
                    >
                      <div className="flex-1">
                        <div className="flex items-center gap-2 mb-1">
                          <p className="font-semibold">{txn.merchant_normalized || txn.merchant || 'Unknown Merchant'}</p>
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
                        <p className="text-sm text-gray-500">
                          {/* Use authorized date (pending_at) if available, fallback to posted_at */}
                          {txn.pending_at ? formatDate(txn.pending_at) : (txn.posted_at ? formatDate(txn.posted_at) : 'No date')}
                          {txn.is_pending && (
                            <span className="ml-2 text-xs px-2 py-0.5 rounded-full bg-yellow-100 text-yellow-700 font-medium">
                              Pending
                            </span>
                          )}
                          {txn.category && ` • ${txn.category}`}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className={`font-bold text-lg ${txn.amount < 0 ? 'text-red-600' : 'text-green-600'}`}>
                          {formatCurrency(Math.abs(txn.amount))}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="p-4 border-t border-gray-200 bg-gray-50">
              <button
                onClick={closeModal}
                className="w-full px-4 py-2 bg-gray-800 text-white rounded-lg hover:bg-gray-700 transition-colors"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Remove Transaction Confirmation Modal */}
      {showRemoveConfirmModal && transactionToRemove && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg p-6 max-w-md w-full mx-4">
            <h3 className="text-xl font-bold mb-4">Remove Transaction from Trip</h3>
            <p className="text-sm text-gray-600 mb-4">
              Are you sure you want to remove <strong>{transactionToRemove.merchant}</strong> from this trip?
            </p>
            <p className="text-xs text-gray-500 mb-6">
              This will unlink the transaction from the trip, but the transaction will still appear in your activity.
            </p>
            
            <div className="flex gap-3">
              <button
                onClick={() => {
                  setShowRemoveConfirmModal(false)
                  setTransactionToRemove(null)
                }}
                disabled={removingTransaction}
                className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                Cancel
              </button>
              <button
                onClick={confirmRemoveTransaction}
                disabled={removingTransaction}
                className="flex-1 px-4 py-2 bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
              >
                {removingTransaction ? 'Removing...' : 'Remove'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Delete Trip Confirmation Modal */}
      {showDeleteTripModal && tripToDelete && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg p-6 max-w-md w-full mx-4">
            <h3 className="text-xl font-bold mb-4">Delete Trip</h3>
            <p className="text-sm text-gray-600 mb-4">
              Are you sure you want to delete <strong>{tripToDelete.name || `Trip to ${tripToDelete.location}`}</strong>?
            </p>
            <p className="text-xs text-gray-500 mb-2">
              This will:
            </p>
            <ul className="text-xs text-gray-500 mb-6 list-disc list-inside space-y-1">
              <li>Unlink all {tripToDelete.transaction_count} transactions from this trip</li>
              <li>Delete the trip permanently</li>
              <li>Transactions will appear in "Travel Expenses Detected" if they match travel categories</li>
            </ul>
            
            <div className="flex gap-3">
              <button
                onClick={() => {
                  setShowDeleteTripModal(false)
                  setTripToDelete(null)
                }}
                disabled={deletingTrip}
                className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                Cancel
              </button>
              <button
                onClick={confirmDeleteTrip}
                disabled={deletingTrip}
                className="flex-1 px-4 py-2 bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:bg-gray-400 disabled:cursor-not-allowed"
              >
                {deletingTrip ? 'Deleting...' : 'Delete Trip'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

