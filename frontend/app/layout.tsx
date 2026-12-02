import type { Metadata, Viewport } from 'next'
import './globals.css'
import { Navigation } from '@/components/Navigation'
import { SupportFaq } from '@/components/SupportFaq'
import { IdleSignOut } from '@/components/IdleSignOut'
import { ToastContainer } from '@/components/Toast'

export const metadata: Metadata = {
  title: 'BeeWise - Personal Finance',
  description: 'Manage your finances with BeeWise',
}

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en">
      <body>
        <IdleSignOut />
        <ToastContainer />
        <div className="min-h-screen bg-gray-50">
          <Navigation />
          <main className="container mx-auto px-4 py-5 md:py-8">
            {children}
          </main>
          <SupportFaq />
        </div>
      </body>
    </html>
  )
}

