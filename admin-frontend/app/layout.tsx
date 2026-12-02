import type { Metadata } from 'next'
import './globals.css'

export const metadata: Metadata = {
  title: 'BeeWise Admin - Platform Management',
  description: 'BeeWise business admin dashboard',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en">
      <body>
        <div className="min-h-screen bg-gray-50">
          <nav className="bg-white shadow">
            <div className="container mx-auto px-4">
              <div className="flex items-center justify-between h-16">
                <div className="flex items-center space-x-8">
                  <a href="/" className="text-2xl font-bold text-primary">
                    🐝 BeeWise Admin
                  </a>
                </div>
              </div>
            </div>
          </nav>
          <main className="container mx-auto px-4 py-8">
            {children}
          </main>
        </div>
      </body>
    </html>
  )
}

