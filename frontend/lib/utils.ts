/**
 * Utility functions
 */

export function formatCurrency(amount: number, currency: string = 'USD'): string {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency,
  }).format(amount)
}

export function formatDate(date: string | Date): string {
  // Handle date-only strings (YYYY-MM-DD) to avoid timezone issues
  let dateObj: Date
  if (typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date)) {
    // Date-only string (YYYY-MM-DD), parse as local date to avoid timezone shift
    const [year, month, day] = date.split('-').map(Number)
    dateObj = new Date(year, month - 1, day)
  } else {
    dateObj = new Date(date)
  }

  return dateObj.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export function formatDateTime(date: string | Date): string {
  // Sync timestamps are stored in UTC. Naive ISO strings have no offset, so treat them as UTC.
  let dateObj: Date
  if (typeof date === 'string') {
    const normalized = /(?:Z|[+-]\d{2}:\d{2})$/.test(date) ? date : `${date}Z`
    dateObj = new Date(normalized)
  } else {
    dateObj = date
  }

  return dateObj.toLocaleString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

