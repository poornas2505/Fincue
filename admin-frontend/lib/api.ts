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

class AdminApiClient {
  private token: string | null = null

  setToken(token: string) {
    this.token = token
    if (typeof window !== 'undefined') {
      // sessionStorage: the admin token is dropped when the tab or browser closes
      sessionStorage.setItem('auth_token', token)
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

    try {
      const response = await fetch(`${getApiUrl()}${endpoint}`, {
        ...options,
        headers,
      })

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
    this.setToken(data.access_token)
    return data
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

