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

class ApiClient {
  private token: string | null = null

  setToken(token: string) {
    this.token = token
    if (typeof window !== 'undefined') {
      // sessionStorage: token is cleared when tab/browser is closed (sign out on app close)
      sessionStorage.setItem('auth_token', token)
      window.dispatchEvent(new Event('auth-changed'))
    }
  }

  getToken(): string | null {
    if (!this.token && typeof window !== 'undefined') {
      this.token = sessionStorage.getItem('auth_token')
    }
    return this.token
  }

  clearToken() {
    this.token = null
    if (typeof window !== 'undefined') {
      sessionStorage.removeItem('auth_token')
      window.dispatchEvent(new Event('auth-changed'))
    }
  }

  private async request(
    endpoint: string,
    options: RequestInit = {}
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

    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      const errorObj = new Error(error.detail || `HTTP ${response.status}`)
      ;(errorObj as any).detail = error // Attach full error object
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
    this.setToken(data.access_token)
    return data
  }

  async register(email: string, password: string, name?: string) {
    const data = await this.request('/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, name }),
    })
    this.setToken(data.access_token)
    return data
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

  async upgradeTier(tier: string) {
    return this.request('/auth/upgrade', {
      method: 'POST',
      body: JSON.stringify({ tier })
    })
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
  getExportUrl(type: 'transactions' | 'holdings' | 'inv_txns'): string {
    const token = this.getToken()
    return `${getApiUrl()}/exports/${type}.csv${token ? `?token=${token}` : ''}`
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

