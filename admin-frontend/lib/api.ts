/**
 * Admin API client for backend communication.
 */

function getApiUrl(): string {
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

class AdminApiClient {
  private token: string | null = null
  private refreshInFlight: Promise<boolean> | null = null

  setSession(tokens: { access_token: string; refresh_token?: string | null }) {
    this.token = tokens.access_token
    if (typeof window !== 'undefined') {
      sessionStorage.setItem(TOKEN_KEY, tokens.access_token)
      if (tokens.refresh_token) {
        sessionStorage.setItem(REFRESH_KEY, tokens.refresh_token)
      }
    }
  }

  setToken(token: string) {
    this.setSession({ access_token: token })
  }

  getToken(): string | null {
    if (!this.token && typeof window !== 'undefined') {
      this.token = sessionStorage.getItem(TOKEN_KEY)
    }
    return this.token
  }

  private getRefreshToken(): string | null {
    return typeof window !== 'undefined' ? sessionStorage.getItem(REFRESH_KEY) : null
  }

  clearToken() {
    this.token = null
    if (typeof window !== 'undefined') {
      sessionStorage.removeItem(TOKEN_KEY)
      sessionStorage.removeItem(REFRESH_KEY)
    }
  }

  /**
   * Swap the refresh token for a new pair. Concurrent callers share one
   * request, because a refresh token only works once.
   */
  private refreshSession(): Promise<boolean> {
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
          this.clearToken()
        }
        return false
      } catch {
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

    try {
      const response = await fetch(`${getApiUrl()}${endpoint}`, {
        ...options,
        headers,
      })

      if (
        response.status === 401 &&
        allowRefresh &&
        !endpoint.startsWith('/auth/login') &&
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
        ;(errorObj as any).detail = error
        throw errorObj
      }

      return response.json()
    } catch (error: any) {
      // Handle network errors
      if (error.name === 'TypeError' && error.message.includes('fetch')) {
        throw new Error('Failed to connect to server. Please check if the backend is running.')
      }
      throw error
    }
  }

  // Auth (using same consumer auth for now)
  async login(email: string, password: string) {
    const data = await this.request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
    this.setSession(data)
    return data
  }

  /** Sign out on the server (every device), then forget the tokens here. */
  async logout() {
    try {
      if (this.getToken()) {
        await this.request('/auth/logout', { method: 'POST', body: JSON.stringify({ all_sessions: true }) })
      }
    } catch {
      // Signing out locally must always work.
    } finally {
      this.clearToken()
    }
  }

  // Admin endpoints
  async getUsers(filters?: { tier?: string; search?: string; limit?: number; offset?: number }) {
    const params = new URLSearchParams(filters as any)
    return this.request(`/admin/users?${params}`)
  }

  async updateUserTier(userId: string, tier: string) {
    return this.request(`/admin/users/${userId}/tier?tier=${tier}`, {
      method: 'PATCH',
    })
  }

  async getStats() {
    return this.request('/admin/stats')
  }
}

export const adminApi = new AdminApiClient()

