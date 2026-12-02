/**
 * API client for backend communication.
 * Backend-agnostic implementation.
 */

/** API origin. Opening the site from another computer uses that computer's view of this host, not localhost. */
export function getApiUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
  if (typeof window === 'undefined') {
    return configured
  }
  if (window.location.protocol === 'https:') {
    return `${window.location.origin}/beewise-api`
  }
  try {
    const api = new URL(configured)
    const host = window.location.hostname
    if (
      (api.hostname === 'localhost' || api.hostname === '127.0.0.1') &&
      host !== 'localhost' &&
      host !== '127.0.0.1'
    ) {
      api.hostname = host
    }
    return api.origin
  } catch {
    return configured
  }
}

const TOKEN_KEY = 'auth_token'
const REFRESH_KEY = 'auth_refresh_token'
// Renew the access token this long before it expires, so code that reads the
// token directly never sends a stale one.
const REFRESH_EARLY_MS = 2 * 60 * 1000
// Endpoints whose 401 means "wrong credentials", not "access token expired".
const NO_REFRESH_ENDPOINTS = ['/auth/login', '/auth/register', '/auth/verify-email', '/auth/refresh', '/auth/google/exchange']

export interface AuthTokens {
  access_token: string
  refresh_token?: string | null
  expires_in?: number | null
}

/** Expiry time of a JWT in milliseconds, or null if it cannot be read. */
function tokenExpiryMs(token: string): number | null {
  try {
    const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const exp = JSON.parse(atob(payload)).exp
    return typeof exp === 'number' ? exp * 1000 : null
  } catch {
    return null
  }
}

class ApiClient {
  private token: string | null = null
  private refreshInFlight: Promise<boolean> | null = null
  private refreshTimer: ReturnType<typeof setTimeout> | null = null
  private codeExchanges = new Map<string, Promise<AuthTokens>>()

  /** Store the access token and, when given, the refresh token of a sign-in. */
  setSession(tokens: AuthTokens) {
    this.token = tokens.access_token
    if (typeof window !== 'undefined') {
      // sessionStorage: tokens are cleared when tab/browser is closed (sign out on app close)
      sessionStorage.setItem(TOKEN_KEY, tokens.access_token)
      if (tokens.refresh_token) {
        sessionStorage.setItem(REFRESH_KEY, tokens.refresh_token)
      }
      this.scheduleRefresh()
      window.dispatchEvent(new Event('auth-changed'))
    }
  }

  setToken(token: string) {
    this.setSession({ access_token: token })
  }

  getToken(): string | null {
    if (!this.token && typeof window !== 'undefined') {
      this.token = sessionStorage.getItem(TOKEN_KEY)
      if (this.token) {
        // First read after a page load: start keeping the token fresh.
        this.scheduleRefresh()
      }
    }
    return this.token
  }

  private getRefreshToken(): string | null {
    return typeof window !== 'undefined' ? sessionStorage.getItem(REFRESH_KEY) : null
  }

  clearToken() {
    this.token = null
    if (this.refreshTimer) {
      clearTimeout(this.refreshTimer)
      this.refreshTimer = null
    }
    if (typeof window !== 'undefined') {
      sessionStorage.removeItem(TOKEN_KEY)
      sessionStorage.removeItem(REFRESH_KEY)
      window.dispatchEvent(new Event('auth-changed'))
    }
  }

  /** Renew the access token shortly before it expires. */
  private scheduleRefresh() {
    if (typeof window === 'undefined') return
    if (this.refreshTimer) {
      clearTimeout(this.refreshTimer)
      this.refreshTimer = null
    }
    const expiresAt = this.token ? tokenExpiryMs(this.token) : null
    if (!expiresAt || !this.getRefreshToken()) return
    const delay = Math.max(expiresAt - Date.now() - REFRESH_EARLY_MS, 0)
    this.refreshTimer = setTimeout(() => {
      this.refreshTimer = null
      void this.refreshSession()
    }, delay)
  }

  /**
   * Swap the refresh token for a new pair. Returns true when a fresh access
   * token is in place. Concurrent callers share one request, because a refresh
   * token only works once.
   */
  refreshSession(): Promise<boolean> {
    if (this.refreshInFlight) return this.refreshInFlight
    const refreshToken = this.getRefreshToken()
    if (!refreshToken) return Promise.resolve(false)

    this.refreshInFlight = (async () => {
      try {
        const response = await fetch(`${getApiUrl()}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh_token: refreshToken }),
        })
        if (response.ok) {
          this.setSession(await response.json())
          return true
        }
        if (response.status === 401) {
          // The session is over (expired, signed out elsewhere, or revoked).
          this.clearToken()
        }
        return false
      } catch {
        // Network problem: keep the session and let the next request try again.
        return false
      } finally {
        this.refreshInFlight = null
      }
    })()
    return this.refreshInFlight
  }

  private async request(
    endpoint: string,
    options: RequestInit = {},
    allowRefresh: boolean = true
  ): Promise<any> {
    const token = this.getToken()
    const headers: HeadersInit = {
      'Content-Type': 'application/json',
      ...options.headers,
    }

    if (token) {
      (headers as any)['Authorization'] = `Bearer ${token}`
    }

    const response = await fetch(`${getApiUrl()}${endpoint}`, {
      ...options,
      headers,
    })

    if (
      response.status === 401 &&
      allowRefresh &&
      !NO_REFRESH_ENDPOINTS.some((path) => endpoint.startsWith(path)) &&
      this.getRefreshToken()
    ) {
      // The access token expired or was revoked. Renew it once and retry.
      if (await this.refreshSession()) {
        return this.request(endpoint, options, false)
      }
    }

    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      const errorObj = new Error(error.detail || `HTTP ${response.status}`)
      ;(errorObj as any).detail = error // Attach full error object
      ;(errorObj as any).status = response.status
      throw errorObj
    }

    return response.json()
  }

  // Auth
  getGoogleAuthUrl(): string {
    return `${getApiUrl()}/auth/google`
  }

  async getGoogleOAuthStatus(): Promise<{ configured: boolean }> {
    return this.request('/auth/google/status', { method: 'GET' })
  }

  async login(email: string, password: string) {
    const data = await this.request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
    this.setSession(data)
    return data
  }

  /**
   * Start a password sign-up. Nobody is signed in yet: the account is created
   * when the emailed link is confirmed with verifyEmail.
   */
  async register(email: string, password: string, name?: string): Promise<{ verification_required: boolean; email_sent: boolean }> {
    return this.request('/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, name }),
    })
  }

  /** Confirm a sign-up link with the sign-up password. Signs the new account in. */
  async verifyEmail(token: string, password: string) {
    const data = await this.request('/auth/verify-email', {
      method: 'POST',
      body: JSON.stringify({ token, password }),
    })
    this.setSession(data)
    return data
  }

  async resendVerification(email: string, password: string) {
    return this.request('/auth/verify-email/resend', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
  }

  /**
   * Finish Google sign-in: swap the single-use code from the redirect for
   * tokens. The code works once, so repeat calls for the same code share one request.
   */
  exchangeGoogleCode(code: string): Promise<AuthTokens> {
    let pending = this.codeExchanges.get(code)
    if (!pending) {
      pending = this.request('/auth/google/exchange', {
        method: 'POST',
        body: JSON.stringify({ code }),
      }).then((data) => {
        this.setSession(data)
        return data as AuthTokens
      })
      this.codeExchanges.set(code, pending)
    }
    return pending
  }

  /**
   * Change the password. Every other device is signed out, and this one
   * carries on with the new tokens the server returns.
   */
  async changePassword(currentPassword: string, newPassword: string) {
    const data = await this.request('/auth/password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    })
    this.setSession(data)
  }

  /**
   * Sign out on the server, then forget the tokens here. By default every
   * device is signed out. Pass allSessions=false to end only this session.
   * The local tokens are cleared even if the server cannot be reached.
   */
  async logout(allSessions: boolean = true) {
    try {
      if (this.getToken()) {
        await this.request('/auth/logout', {
          method: 'POST',
          body: JSON.stringify({ all_sessions: allSessions, refresh_token: this.getRefreshToken() }),
        })
      }
    } catch {
      // Signing out locally must always work.
    } finally {
      this.clearToken()
    }
  }


  // Link
  async createLinkToken(options?: { update_mode?: boolean; item_id?: string }) {
    return this.request('/link/token', {
      method: 'POST',
      body: JSON.stringify(options || {}),
    })
  }

  async refreshLinkedAccounts(itemId: string) {
    return this.request(`/link/items/${itemId}/refresh-accounts`, {
      method: 'POST',
    })
  }

  async getReplacementPreview(accountId: string) {
    return this.request(`/accounts/${accountId}/replacement-preview`)
  }

  async keepAccountInactive(accountId: string) {
    return this.request(`/accounts/${accountId}/keep-inactive`, { method: 'POST' })
  }

  async mergeReplacement(oldAccountId: string, newAccountId: string, waivedTransactionIds: number[] = []) {
    return this.request('/accounts/merge-replacement', {
      method: 'POST',
      body: JSON.stringify({
        old_account_id: oldAccountId,
        new_account_id: newAccountId,
        confirm_permanent: true,
        waived_transaction_ids: waivedTransactionIds,
      }),
    })
  }

  async exchangePublicToken(publicToken: string, metadata: any) {
    return this.request('/link/exchange', {
      method: 'POST',
      body: JSON.stringify({ public_token: publicToken, metadata }),
    })
  }

  async removeItem(itemId: string) {
    return this.request(`/items/${itemId}`, { method: 'DELETE' })
  }


  // Sync
  async syncTransactions(itemId: string, backfillDays: number = 90) {
    return this.request('/sync/transactions', {
      method: 'POST',
      body: JSON.stringify({ item_id: itemId, backfill_days: backfillDays }),
    })
  }

  // Read APIs
  async getOverview() {
    return this.request('/me/overview')
  }

  async getFinanceHealth() {
    return this.request('/me/finance-health', { method: 'POST' })
  }

  async getFinanceReview() {
    return this.request('/me/finance-review')
  }

  async askFinanceChat(
    message: string,
    history: { role: 'user' | 'assistant'; content: string }[],
  ) {
    return this.request('/me/finance-chat', {
      method: 'POST',
      body: JSON.stringify({ message, history }),
    })
  }

  async getCurrentUser() {
    return this.request('/auth/me')
  }

  async getAccounts(filters?: { owner?: string; institution?: string }) {
    const params = new URLSearchParams(filters as any)
    return this.request(`/accounts?${params}`)
  }

  async getTransactions(filters?: {
    from_date?: string
    to_date?: string
    category?: string
    merchant?: string
    q?: string
    account_id?: string
    trip_id?: string
    limit?: number
    offset?: number
    all?: boolean
  }) {
    const params = new URLSearchParams()
    if (filters) {
      Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== null) {
          params.append(key, String(value))
        }
      })
    }
    return this.request(`/transactions?${params}`)
  }

  async getInvestmentPortfolio() {
    return this.request('/investments/portfolio')
  }



  // Insights
  async getMonthlyBalances(months: number = 12) {
    return this.request(`/insights/monthly-balances?months=${months}`)
  }

  async getMonthlyExpenses(months: number = 12) {
    return this.request(`/insights/monthly-expenses?months=${months}`)
  }

  async getCategoryBreakdown(startDate: string, endDate: string, accountId?: string) {
    const params = new URLSearchParams({ 
      start_date: startDate, 
      end_date: endDate,
      ...(accountId && { account_id: accountId })
    })
    return this.request(`/insights/category-breakdown?${params}`)
  }

  async getSubscriptions(minMonths: number = 6) {
    return this.request(`/insights/subscriptions?min_months=${minMonths}`)
  }

  // Exports
  /**
   * Download a CSV export. The token goes in the Authorization header like
   * every other request, never in the URL.
   */
  async downloadExport(type: 'transactions' | 'holdings' | 'inv_txns'): Promise<void> {
    const fetchCsv = () =>
      fetch(`${getApiUrl()}/exports/${type}.csv`, {
        headers: { Authorization: `Bearer ${this.getToken() ?? ''}` },
      })
    let response = await fetchCsv()
    if (response.status === 401 && (await this.refreshSession())) {
      response = await fetchCsv()
    }
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new Error(error.detail || `HTTP ${response.status}`)
    }
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement('a')
    link.href = url
    link.download = `${type}.csv`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  }

  // Google Drive (commented out – uncomment when enabling Save to Drive)
  // async getDriveStatus(): Promise<{ connected: boolean }> {
  //   return this.request('/drive/status', { method: 'GET' })
  // }
  // async saveFileToDrive(
  //   filename: string,
  //   contentBase64: string,
  //   mimeType: string = 'application/octet-stream'
  // ): Promise<{ success: boolean; file_id?: string; name?: string; webViewLink?: string }> {
  //   return this.request('/drive/save', {
  //     method: 'POST',
  //     body: JSON.stringify({
  //       filename,
  //       content_base64: contentBase64,
  //       mime_type: mimeType,
  //     }),
  //   })
  // }

  // Collaborators
  async getCollaborators() {
    return this.request('/collaborators', { method: 'GET' })
  }

  async addCollaborator(email: string, accessLevel: string = 'viewer', relationshipType?: string) {
    return this.request('/collaborators', {
      method: 'POST',
      body: JSON.stringify({
        email,
        access_level: accessLevel,
        relationship_type: relationshipType || null
      })
    })
  }

  async updateCollaboratorAccessLevel(id: string, level: string) {
    return this.request(`/collaborators/${id}/access-level`, {
      method: 'PUT',
      body: JSON.stringify({ access_level: level })
    })
  }

  async updateCollaboratorRelationshipType(id: string, type: string | null) {
    return this.request(`/collaborators/${id}/relationship-type`, {
      method: 'PUT',
      body: JSON.stringify({ relationship_type: type })
    })
  }

  async removeCollaborator(id: string) {
    return this.request(`/collaborators/${id}`, { method: 'DELETE' })
  }

  // Invitations
  async getInvitations() {
    return this.request('/collaborators/invitations', { method: 'GET' })
  }

  async acceptInvitation(code?: string, token?: string) {
    return this.request('/collaborators/accept', {
      method: 'POST',
      body: JSON.stringify({
        code: code || null,
        token: token || null
      })
    })
  }

  // Account holder name
  async updateAccountHolderName(accountId: string, holderName: string) {
    return this.request(`/accounts/${accountId}/holder-name`, {
      method: 'PUT',
      body: JSON.stringify({ account_holder_name: holderName })
    })
  }

  async getAvailableAccountHolderNames(accountId: string) {
    return this.request(`/accounts/${accountId}/available-names`, { method: 'GET' })
  }

  // User profile
  async updateUserName(name: string) {
    return this.request('/auth/me/name', {
      method: 'PUT',
      body: JSON.stringify({ name })
    })
  }

  async updateUserFirstName(firstName: string) {
    return this.request('/auth/me/first-name', {
      method: 'PUT',
      body: JSON.stringify({ first_name: firstName })
    })
  }

  async updateUserLocation(location: { city?: string; zipcode?: string; state?: string; country?: string }) {
    return this.request('/auth/me/location', {
      method: 'PUT',
      body: JSON.stringify(location)
    })
  }

  async lookupLocationFromZipcode(zipcode: string) {
    return this.request(`/auth/location/zipcode/${zipcode}`, { method: 'GET' })
  }

  // Trips
  async detectTravelCategoryTransactions() {
    return this.request('/trips/travel-category', { method: 'GET' })
  }

  async confirmTrip(trip: { name?: string; location?: string; start_date?: string; end_date?: string; transaction_ids: number[]; existing_trip_id?: string }) {
    return this.request('/trips/confirm', {
      method: 'POST',
      body: JSON.stringify(trip)
    })
  }

  async getTrips(startDate?: string, endDate?: string) {
    const params = new URLSearchParams()
    if (startDate) params.append('start_date', startDate)
    if (endDate) params.append('end_date', endDate)
    return this.request(`/trips?${params}`, { method: 'GET' })
  }

  async updateTrip(tripId: string, updates: { name?: string; location?: string; start_date?: string; end_date?: string }) {
    return this.request(`/trips/${tripId}`, {
      method: 'PUT',
      body: JSON.stringify(updates)
    })
  }

  async removeTransactionFromTrip(tripId: string, transactionId: number) {
    return this.request(`/trips/${tripId}/transactions/${transactionId}`, {
      method: 'DELETE'
    })
  }

  async deleteTrip(tripId: string) {
    return this.request(`/trips/${tripId}`, {
      method: 'DELETE'
    })
  }
}

export const api = new ApiClient()

