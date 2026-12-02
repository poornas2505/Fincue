'use client'

import { useEffect, useRef, useCallback } from 'react'
import { usePathname } from 'next/navigation'
import { api } from '@/lib/api'

const IDLE_MINUTES = 10
const IDLE_MS = IDLE_MINUTES * 60 * 1000

/**
 * Clears auth and redirects to home (login) after IDLE_MINUTES of no activity.
 * Only runs when the user has a token (is logged in).
 * Activity: mousemove, keydown, click, scroll, touchstart.
 */
export function IdleSignOut() {
  const pathname = usePathname()
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const clearTokenAndRedirect = useCallback(() => {
    // End this session on the server too. Other devices stay signed in.
    api.logout(false).finally(() => {
      window.location.href = '/'
    })
  }, [])

  const resetTimer = useCallback(() => {
    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current)
      timeoutRef.current = null
    }
    timeoutRef.current = setTimeout(clearTokenAndRedirect, IDLE_MS)
  }, [clearTokenAndRedirect])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const token = api.getToken()
    if (!token) return

    const events = ['mousemove', 'keydown', 'click', 'scroll', 'touchstart']
    events.forEach((ev) => window.addEventListener(ev, resetTimer))
    resetTimer()

    return () => {
      events.forEach((ev) => window.removeEventListener(ev, resetTimer))
      if (timeoutRef.current) clearTimeout(timeoutRef.current)
    }
  }, [pathname, resetTimer])

  return null
}
