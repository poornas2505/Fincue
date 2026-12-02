'use client'

import { FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '@/lib/api'

type ChatMessage = { role: 'user' | 'assistant'; content: string }

function errorText(err: unknown): string {
  const message = err instanceof Error ? err.message : ''
  if (!message || message === 'Failed to fetch') {
    return 'The server could not be reached. Try again.'
  }
  return message
}

export function FinanceChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [chatError, setChatError] = useState<string | null>(null)
  const sendingRef = useRef(false)
  const transcriptRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const node = transcriptRef.current
    if (node) node.scrollTop = node.scrollHeight
  }, [messages, sending, chatError])

  const sendChat = async (event: FormEvent) => {
    event.preventDefault()
    const text = draft.trim()
    if (!text || sendingRef.current) return
    const history = messages.slice(-8)
    sendingRef.current = true
    setSending(true)
    setChatError(null)
    setDraft('')
    setMessages((prev) => [...prev, { role: 'user', content: text }])
    try {
      const result = await api.askFinanceChat(text, history)
      if (!result?.reply) {
        throw new Error('The local model returned an empty reply.')
      }
      setMessages((prev) => [...prev, { role: 'assistant', content: result.reply }])
    } catch (err: unknown) {
      setMessages((prev) => prev.slice(0, -1))
      setDraft(text)
      setChatError(errorText(err))
    } finally {
      sendingRef.current = false
      setSending(false)
    }
  }

  return (
    <div className="card min-w-0 overflow-hidden">
      <h3 className="text-lg font-semibold">Ask about your finances</h3>
      <p className="mt-1 text-sm text-gray-600">
        Questions stay on this computer. The model sees the totals on this page and can look up charges.
      </p>
      <div
        ref={transcriptRef}
        aria-live="polite"
        className="mt-4 max-h-72 min-w-0 space-y-3 overflow-y-auto overflow-x-hidden"
      >
        {messages.length === 0 && !sending && (
          <p className="text-sm text-gray-500">
            Ask about cash, spending, or a specific charge.
          </p>
        )}
        {messages.map((message, index) => (
          <div
            key={`${message.role}-${index}`}
            className={`max-w-full rounded-lg px-3 py-2 ${
              message.role === 'user' ? 'bg-amber-50' : 'bg-gray-100'
            }`}
          >
            <p className="text-xs font-medium text-gray-500">
              {message.role === 'user' ? 'You' : 'BeeWise'}
            </p>
            <p className="mt-1 whitespace-pre-wrap break-words text-sm text-gray-800">
              {message.content}
            </p>
          </div>
        ))}
        {sending && (
          <p className="text-sm text-gray-500">
            Sending… the model on this computer can take a minute.
          </p>
        )}
      </div>
      {chatError && (
        <p className="mt-3 break-words text-sm text-red-700">{chatError}</p>
      )}
      <form onSubmit={sendChat} className="mt-4 flex w-full min-w-0 flex-col gap-2 sm:flex-row sm:items-center">
        <label className="sr-only" htmlFor="finance-chat">
          Question
        </label>
        <input
          id="finance-chat"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          disabled={sending}
          maxLength={2000}
          placeholder="Ask about spending or a merchant"
          autoComplete="off"
          enterKeyHint="send"
          className="w-full min-w-0 flex-1 rounded-md border border-gray-300 bg-white px-3 py-2 text-base text-gray-900 placeholder:text-gray-400 disabled:bg-gray-50"
        />
        <button
          type="submit"
          disabled={sending || !draft.trim()}
          className="btn-primary w-full shrink-0 sm:w-auto disabled:opacity-60"
        >
          {sending ? 'Sending...' : 'Send'}
        </button>
      </form>
    </div>
  )
}
