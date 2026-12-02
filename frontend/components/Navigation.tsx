'use client'

import { useEffect, useState, useRef } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { api } from '@/lib/api'

interface User {
  id: string
  email: string
  name: string | null
  tier: 'Basic' | 'Plus' | 'Pro'
}

export function Navigation() {
  const pathname = usePathname()
  const router = useRouter()
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [isAuthenticated, setIsAuthenticated] = useState(false)
  const [mounted, setMounted] = useState(false)
  const [moreOpen, setMoreOpen] = useState(false)
  const prevAuthRef = useRef(false)

  useEffect(() => {
    setMoreOpen(false)
  }, [pathname])

  useEffect(() => {
    setMounted(true)
    
    // Function to check and update auth status
    const checkAuth = () => {
      const token = api.getToken()
      const nowAuthenticated = !!token
      const prevAuthenticated = prevAuthRef.current
      
      if (nowAuthenticated !== prevAuthenticated) {
        // Auth status changed
        prevAuthRef.current = nowAuthenticated
        setIsAuthenticated(nowAuthenticated)
        
        if (nowAuthenticated) {
          // Just logged in - load user info
          setLoading(true)
          loadUserInfo()
        } else {
          // Just logged out
          setUser(null)
          setLoading(false)
        }
      } else if (nowAuthenticated && !user) {
        // Already authenticated but user data not loaded
        setLoading(true)
        loadUserInfo()
      }
    }
    
    // Initial check
    const token = api.getToken()
    const initialAuth = !!token
    prevAuthRef.current = initialAuth
    setIsAuthenticated(initialAuth)
    
    if (initialAuth) {
      setLoading(true)
      loadUserInfo()
    } else {
      setLoading(false)
    }
    
    // Listen for storage changes (when token is set/cleared in other tabs)
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'auth_token') {
        checkAuth()
      }
    }
    
    // Listen for custom event when login happens (same window)
    const handleAuthChange = () => {
      checkAuth()
    }
    
    window.addEventListener('storage', handleStorageChange)
    window.addEventListener('auth-changed', handleAuthChange)
    
    return () => {
      window.removeEventListener('storage', handleStorageChange)
      window.removeEventListener('auth-changed', handleAuthChange)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []) // Empty deps - only run on mount, events handle updates

  const loadUserInfo = async () => {
    try {
      const userData = await api.getCurrentUser()
      console.log('Navigation: Loaded user data:', userData)
      setUser(userData)
      setIsAuthenticated(true)
    } catch (error: any) {
      console.error('Navigation: Failed to load user info:', error)
      // If auth error, user is not authenticated
      if (error?.message?.includes('401') || error?.message?.includes('authenticated')) {
        setIsAuthenticated(false)
        api.clearToken()
      }
    } finally {
      setLoading(false)
    }
  }

  const getTierColor = (tier: string) => {
    switch (tier) {
      case 'Basic':
        return 'bg-gray-100 text-gray-800 border-gray-300'
      case 'Plus':
        return 'bg-blue-100 text-blue-800 border-blue-300'
      case 'Pro':
        return 'bg-purple-100 text-purple-800 border-purple-300'
      default:
        return 'bg-gray-100 text-gray-800 border-gray-300'
    }
  }

  const handleUpgradeClick = () => {
    router.push('/settings')
  }

  const links = [
    { href: '/', label: 'Overview' },
    { href: '/accounts', label: 'Accounts' },
    { href: '/activity', label: 'Activity' },
    { href: '/insights', label: 'Insights' },
    { href: '/investments', label: 'Investments' },
    { href: '/properties', label: 'Properties' },
    { href: '/profile', label: 'Profile' },
    { href: '/settings', label: 'Settings' },
  ]
  const phoneLinks = links.slice(0, 4)
  const moreLinks = links.slice(4)
  const moreActive = moreLinks.some((link) => link.href === pathname)

  const handleSignOut = async () => {
    // Revokes the session on the server, then clears the tokens in this tab.
    await api.logout()
    setIsAuthenticated(false)
    setUser(null)
    // Force a full page reload to clear all state and show login screen
    window.location.href = '/'
  }

  // Don't render anything until mounted (prevents hydration mismatch)
  if (!mounted) {
    return (
      <nav className="sticky top-0 z-50 bg-white shadow">
        <div className="container mx-auto px-4">
          <div className="flex items-center justify-between h-16">
            <Link href="/" className="text-2xl font-bold text-primary">
              🐝 BeeWise
            </Link>
          </div>
        </div>
      </nav>
    )
  }

  // Don't show navigation if user is not authenticated
  if (!isAuthenticated) {
    return null
  }

  const linkClass = (href: string) =>
    `px-3 py-2 rounded-md text-sm font-medium transition-colors ${
      pathname === href
        ? 'bg-primary text-gray-900'
        : 'text-gray-700 hover:bg-gray-100'
    }`

  return (
    <>
    <nav className="sticky top-0 z-50 bg-white pt-[env(safe-area-inset-top)] shadow">
      <div className="container mx-auto px-4">
        <div className="flex items-center justify-between h-14 md:h-16">
          <div className="flex items-center md:space-x-8 min-w-0">
            <Link href="/" className="text-xl md:text-2xl font-bold text-primary shrink-0">
              🐝 BeeWise
            </Link>
            
            {/* Tier Badge */}
            {loading && (
              <div className="px-3 py-1 text-xs text-gray-500">Loading...</div>
            )}
            {!loading && user && (
              <div className="flex items-center gap-2">
                <span className={`px-3 py-1.5 rounded-md text-xs font-bold border-2 ${getTierColor(user.tier)}`}>
                  {user.tier}
                </span>
                {(user.tier === 'Basic' || user.tier === 'Plus') && (
                  <button
                    onClick={handleUpgradeClick}
                    className="px-2 py-1 text-xs font-semibold text-primary hover:text-primary/80 hover:underline transition-colors"
                  >
                    View plans →
                  </button>
                )}
              </div>
            )}
            
            <div className="hidden md:flex space-x-4">
              {links.map((link) => (
                <Link
                  key={link.href}
                  href={link.href}
                  className={linkClass(link.href)}
                >
                  {link.label}
                </Link>
              ))}
            </div>
          </div>
          {isAuthenticated && (
            <button
              onClick={handleSignOut}
              className="hidden md:block text-sm text-gray-600 hover:text-gray-900 transition-colors"
            >
              Sign Out
            </button>
          )}
        </div>
      </div>
      <div className="md:hidden border-t border-gray-200" aria-label="Phone">
        <div className="grid grid-cols-5">
          {phoneLinks.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              className={`flex min-h-12 items-center justify-center px-1 text-center text-xs font-medium ${
                pathname === link.href ? 'text-gray-900' : 'text-gray-500'
              }`}
            >
              <span className={`rounded-full px-2 py-1 ${pathname === link.href ? 'bg-primary' : ''}`}>
                {link.label}
              </span>
            </Link>
          ))}
          <button
            type="button"
            onClick={() => setMoreOpen((open) => !open)}
            className={`min-h-12 text-xs font-medium ${moreActive || moreOpen ? 'text-gray-900' : 'text-gray-500'}`}
          >
            <span className={`rounded-full px-2 py-1 ${moreActive || moreOpen ? 'bg-primary' : ''}`}>More</span>
          </button>
        </div>
        {moreOpen && (
          <div className="border-t border-gray-100 bg-white">
            {moreLinks.map((link) => (
              <Link
                key={link.href}
                href={link.href}
                className={`block px-4 py-3 text-base ${pathname === link.href ? 'bg-primary/40 font-medium' : 'text-gray-800'}`}
              >
                {link.label}
              </Link>
            ))}
            <button
              type="button"
              onClick={handleSignOut}
              className="block w-full px-4 py-3 text-left text-base text-gray-800"
            >
              Sign Out
            </button>
          </div>
        )}
      </div>
    </nav>
    </>
  )
}

