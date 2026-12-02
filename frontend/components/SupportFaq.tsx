'use client'

import { useState } from 'react'
import { usePathname } from 'next/navigation'
import { getFaqForPath } from '@/lib/faq-content'

type PanelTab = 'faqs' | 'contact'

export function SupportFaq() {
  const pathname = usePathname()
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<PanelTab>('faqs')
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null)
  const faqs = getFaqForPath(pathname || '/')

  return (
    <>
      {/* Floating button at bottom right */}
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed top-3 right-3 z-50 flex items-center gap-2 rounded-full bg-primary px-3 py-1.5 text-sm font-medium text-gray-900 shadow-lg hover:bg-primary/90 transition-colors md:top-auto md:bottom-6 md:right-6 md:px-4 md:py-2.5"
        aria-label="Open Support"
      >
        <span>Support</span>
      </button>

      {/* Overlay */}
      {open && (
        <div
          className="fixed inset-0 z-50 bg-black/30"
          aria-hidden
          onClick={() => setOpen(false)}
        />
      )}

      {/* Slide-out panel */}
      <div
        className={`fixed top-0 right-0 z-50 h-full w-full max-w-md bg-white shadow-xl transition-transform duration-200 ease-out ${
          open ? 'translate-x-0' : 'translate-x-full'
        }`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="support-panel-title"
      >
        <div className="flex h-full flex-col">
          <div className="flex items-center justify-between border-b border-gray-200 px-4 py-3">
            <h2 id="support-panel-title" className="text-lg font-semibold text-gray-900">
              {tab === 'faqs' ? 'FAQs' : 'Contact support'}
            </h2>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded p-1.5 text-gray-500 hover:bg-gray-100 hover:text-gray-700"
              aria-label="Close"
            >
              <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>
          <div className="flex border-b border-gray-200 px-4">
            <button
              type="button"
              onClick={() => setTab('faqs')}
              className={`px-3 py-2.5 text-sm font-medium border-b-2 -mb-px transition-colors ${
                tab === 'faqs'
                  ? 'border-primary text-gray-900'
                  : 'border-transparent text-gray-500 hover:text-gray-700'
              }`}
            >
              FAQs
            </button>
            <button
              type="button"
              onClick={() => setTab('contact')}
              className={`px-3 py-2.5 text-sm font-medium border-b-2 -mb-px transition-colors ${
                tab === 'contact'
                  ? 'border-primary text-gray-900'
                  : 'border-transparent text-gray-500 hover:text-gray-700'
              }`}
            >
              Contact support
            </button>
          </div>
          <div className="flex-1 overflow-y-auto px-4 py-3">
            {tab === 'faqs' ? (
              faqs.length === 0 ? (
                <p className="text-sm text-gray-500">No FAQs for this page yet. Check back later or contact support.</p>
              ) : (
                <ul className="space-y-2">
                  {faqs.map((faq, index) => (
                    <li key={index} className="rounded-lg border border-gray-200 bg-gray-50/50">
                      <button
                        type="button"
                        onClick={() => setExpandedIndex(expandedIndex === index ? null : index)}
                        className="flex w-full items-center justify-between px-3 py-2.5 text-left text-sm font-medium text-gray-900 hover:bg-gray-100/80 rounded-lg"
                      >
                        {faq.question}
                        <svg
                          className={`h-4 w-4 shrink-0 text-gray-500 transition-transform ${
                            expandedIndex === index ? 'rotate-180' : ''
                          }`}
                          fill="none"
                          viewBox="0 0 24 24"
                          stroke="currentColor"
                        >
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                        </svg>
                      </button>
                      {expandedIndex === index && (
                        <div className="border-t border-gray-200 px-3 py-2.5 text-sm text-gray-600">
                          {faq.answer}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )
            ) : (
              <div className="space-y-4 text-sm text-gray-600">
                <p>
                  For account issues, billing, or technical help, reach out and we’ll get back to you as soon as we can.
                </p>
                <p>
                  <strong className="text-gray-900">Email:</strong>{' '}
                  <a
                    href="mailto:support@beewise.app"
                    className="text-primary hover:underline font-medium"
                  >
                    support@beewise.app
                  </a>
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  )
}
