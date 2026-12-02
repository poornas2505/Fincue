'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { formatCurrency, formatDate } from '@/lib/utils'
import { api } from '@/lib/api'
import { FinanceChat } from '@/components/FinanceChat'

interface CashflowSummary {
  period_days: number
  income: number
  expenses: number
  net: number
}

interface UpcomingPayment {
  account_name: string
  account_type: string
  account_subtype: string
  mask: string | null
  institution_id: string
  next_payment_due_date: string
  minimum_payment_amount: number | null
  statement_balance: number | null
  is_overdue: boolean | null
}

interface OverviewData {
  total_cash: number
  total_investments: number
  cashflow_30d: CashflowSummary
  cashflow_90d: CashflowSummary
  runway_months: number | null
  unrealized_pl: number | null
  upcoming_payments?: UpcomingPayment[]
}

export interface SyncAlert {
  id: string
  name?: string
  mask?: string | null
  institution_name?: string
  review_state?: string | null
  needs_relink?: boolean
}

interface Props {
  data: OverviewData
  alerts?: SyncAlert[]
}

export function OverviewDashboard({ data, alerts = [] }: Props) {
  const [healthNote, setHealthNote] = useState<string | null>(null)
  const [healthLoading, setHealthLoading] = useState(false)
  const [healthError, setHealthError] = useState<string | null>(null)
  const [hourlyReview, setHourlyReview] = useState<{
    assessment: string | null
    created_at: string | null
  } | null>(null)

  useEffect(() => {
    let cancelled = false
    const loadReview = async () => {
      try {
        const result = await api.getFinanceReview()
        if (!cancelled) setHourlyReview(result)
      } catch {
        if (!cancelled) setHourlyReview(null)
      }
    }
    loadReview()
    const timer = window.setInterval(loadReview, 5 * 60 * 1000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [])

  const askHealth = async () => {
    setHealthLoading(true)
    setHealthError(null)
    try {
      const result = await api.getFinanceHealth()
      setHealthNote(result.assessment)
    } catch (err: any) {
      setHealthError(err?.message || 'The local model could not write a note.')
    } finally {
      setHealthLoading(false)
    }
  }

  // Parse numeric values (they come as strings from Decimal fields)
  const totalCash = parseFloat(data.total_cash as any) || 0
  const totalInvestments = parseFloat(data.total_investments as any) || 0
  const netWorth = totalCash + totalInvestments
  
  return (
    <div className="space-y-6">
      {/* Totals */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <div className="card">
          <h3 className="text-sm font-medium text-gray-600 mb-2">Total Cash</h3>
          <p className="text-3xl font-bold text-gray-900">
            {formatCurrency(totalCash)}
          </p>
        </div>
        
        <div className="card">
          <h3 className="text-sm font-medium text-gray-600 mb-2">Total Investments</h3>
          <p className="text-3xl font-bold text-gray-900">
            {formatCurrency(totalInvestments)}
          </p>
        </div>
        
        <div className="card">
          <h3 className="text-sm font-medium text-gray-600 mb-2">Net Worth</h3>
          <p className="text-3xl font-bold text-gray-900">
            {formatCurrency(netWorth)}
          </p>
        </div>
      </div>

      <div className="card">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="text-lg font-semibold">Financial health</h3>
            <p className="mt-1 text-sm text-gray-600">
              A note from the model on this computer, using the totals on this page.
            </p>
          </div>
          <button
            type="button"
            onClick={askHealth}
            disabled={healthLoading}
            className="btn-primary w-full sm:w-auto disabled:opacity-60"
          >
            {healthLoading ? 'Reading your totals...' : healthNote ? 'Ask again' : 'Check finances'}
          </button>
        </div>
        {healthError && (
          <p className="mt-4 text-sm text-red-700">{healthError}</p>
        )}
        {healthNote && (
          <p className="mt-4 whitespace-pre-wrap break-words text-gray-800">{healthNote}</p>
        )}
        <div className="mt-4 border-t border-gray-200 pt-4">
          <h4 className="text-base font-semibold">Hourly review</h4>
          <p className="mt-1 text-sm text-gray-600">
            The full summary catalog, read once an hour on this computer.
          </p>
          {hourlyReview?.assessment ? (
            <>
              <p className="mt-2 text-xs text-gray-500">
                {hourlyReview.created_at
                  ? new Date(
                      hourlyReview.created_at.endsWith('Z') || hourlyReview.created_at.includes('+')
                        ? hourlyReview.created_at
                        : `${hourlyReview.created_at}Z`
                    ).toLocaleString()
                  : ''}
              </p>
              <p className="mt-3 whitespace-pre-wrap break-words text-gray-800">{hourlyReview.assessment}</p>
            </>
          ) : (
            <p className="mt-3 text-sm text-gray-600">
              The first review is running. It will show here when the model finishes.
            </p>
          )}
        </div>
      </div>

      <FinanceChat />

      {/* Upcoming Payments */}
      {data.upcoming_payments && data.upcoming_payments.length > 0 && (
        <div className="card border-l-4 border-l-amber-400">
          <h3 className="text-lg font-semibold mb-3">Upcoming Payments</h3>
          <div className="divide-y divide-gray-100">
            {data.upcoming_payments.map((p, i) => {
              const dueDate = new Date(p.next_payment_due_date + 'T00:00:00')
              const today = new Date()
              today.setHours(0, 0, 0, 0)
              const diffDays = Math.round((dueDate.getTime() - today.getTime()) / (1000 * 60 * 60 * 24))
              const urgency = diffDays <= 1 ? 'text-red-600 font-semibold' : diffDays <= 3 ? 'text-amber-600 font-medium' : 'text-gray-700'
              const dueLabel = diffDays === 0 ? 'Due today' : diffDays === 1 ? 'Due tomorrow' : `Due in ${diffDays} days`

              return (
                <div key={i} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="font-medium text-gray-900">
                      {p.account_name}{p.mask ? ` (...${p.mask})` : ''}
                    </p>
                    <p className={`text-sm ${urgency}`}>
                      {dueLabel} &middot; {formatDate(p.next_payment_due_date)}
                    </p>
                  </div>
                  <div className="text-right">
                    {p.minimum_payment_amount != null && (
                      <p className="font-semibold text-gray-900">
                        {formatCurrency(p.minimum_payment_amount)}
                        <span className="text-xs text-gray-500 font-normal ml-1">min</span>
                      </p>
                    )}
                    {p.statement_balance != null && (
                      <p className="text-sm text-gray-500">
                        Balance: {formatCurrency(p.statement_balance)}
                      </p>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      <div className="card border-l-4 border-l-amber-400">
        <h3 className="text-lg font-semibold mb-3">Alerts</h3>
        {alerts.length === 0 ? (
          <p className="text-sm text-gray-600">No sync issues.</p>
        ) : (
          <div className="divide-y divide-gray-100">
            {alerts.map((alert) => {
              const bank = alert.institution_name || 'This bank'
              const number = alert.mask ? `••••${alert.mask}` : alert.name || 'this account'
              const message = alert.review_state === 'held'
                ? `The previous Fix for ${bank} account ${number} is in progress. This account stays locked until it is merged with the new card.`
                : alert.review_state === 'replacement'
                  ? `${bank} account ${number} is ready to merge with the new card. It stays locked until that merge is confirmed.`
                  : alert.review_state === 'missing'
                    ? `${bank} account ${number} has stopped updating.`
                    : `${bank} account ${number} needs to be reconnected before it can sync.`
              const actionable = alert.review_state !== 'held'
              return (
                <div key={alert.id} className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between">
                  <p className="text-sm text-gray-800">{message}</p>
                  {actionable && (
                    <Link
                      href={`/accounts?fix=${alert.id}`}
                      className="btn-primary inline-flex justify-center text-center"
                    >
                      {alert.review_state === 'replacement' ? 'Review merge' : 'Fix'}
                    </Link>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Cashflow */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="card">
          <h3 className="text-lg font-semibold mb-4">30-Day Cashflow</h3>
          <div className="space-y-3">
            <div className="flex justify-between">
              <span className="text-gray-600">Income</span>
              <span className="font-medium text-green-600">
                {formatCurrency(parseFloat(data.cashflow_30d.income as any) || 0)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-gray-600">Expenses</span>
              <span className="font-medium text-red-600">
                {formatCurrency(parseFloat(data.cashflow_30d.expenses as any) || 0)}
              </span>
            </div>
            <div className="flex justify-between border-t pt-3">
              <span className="font-semibold">Net</span>
              <span className={`font-semibold ${(parseFloat(data.cashflow_30d.net as any) || 0) >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                {formatCurrency(parseFloat(data.cashflow_30d.net as any) || 0)}
              </span>
            </div>
          </div>
        </div>

        <div className="card">
          <h3 className="text-lg font-semibold mb-4">90-Day Cashflow</h3>
          <div className="space-y-3">
            <div className="flex justify-between">
              <span className="text-gray-600">Income</span>
              <span className="font-medium text-green-600">
                {formatCurrency(parseFloat(data.cashflow_90d.income as any) || 0)}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-gray-600">Expenses</span>
              <span className="font-medium text-red-600">
                {formatCurrency(parseFloat(data.cashflow_90d.expenses as any) || 0)}
              </span>
            </div>
            <div className="flex justify-between border-t pt-3">
              <span className="font-semibold">Net</span>
              <span className={`font-semibold ${(parseFloat(data.cashflow_90d.net as any) || 0) >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                {formatCurrency(parseFloat(data.cashflow_90d.net as any) || 0)}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Runway */}
      {data.runway_months !== null && (
        <div className="card">
          <h3 className="text-lg font-semibold mb-2">Runway</h3>
          <p className="text-2xl font-bold text-gray-900">
            {(parseFloat(data.runway_months as any) || 0).toFixed(1)} months
          </p>
          <p className="text-sm text-gray-600 mt-1">
            Based on current spending rate
          </p>
        </div>
      )}
    </div>
  )
}

