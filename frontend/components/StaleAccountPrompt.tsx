'use client'

import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { formatCurrency, formatDate } from '@/lib/utils'

type Step =
  | 'active'
  | 'number'
  | 'new-card'
  | 'reconnect'
  | 'warning'
  | 'kept'

interface StaleAccountPromptProps {
  account: any
  onReconnect: (itemId: string) => void
  onChanged: () => void
  promptNonce?: number
}

function maskLabel(mask?: string) {
  return mask ? `••••${mask}` : 'this account'
}

function MergeChoice({
  preview,
  busy,
  onMerge,
  onDiscard,
}: {
  preview: any
  busy: boolean
  onMerge: (waivedIds: number[]) => void
  onDiscard: () => void
}) {
  const mismatches = preview.mismatches || []
  const [waived, setWaived] = useState<number[]>([])
  const waivedSet = new Set(waived)
  const allWaived = mismatches.every((row: any) => waivedSet.has(row.id))
  const oldest = preview.oldest_only_old ? formatDate(preview.oldest_only_old) : null

  const toggle = (id: number) => {
    setWaived((current) => (
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id]
    ))
  }

  return (
    <div className="space-y-2">
      <p className="text-sm font-semibold text-amber-800">This is permanent.</p>
      <p className="text-sm text-gray-700">
        Account {maskLabel(preview.old_mask)} and account {maskLabel(preview.new_mask)} will become one account, the new account {maskLabel(preview.new_mask)}.
        {' '}{preview.overlap_charges} matching charges keep the copy from {maskLabel(preview.old_mask)}. The copy on {maskLabel(preview.new_mask)} is removed.
        {' '}{preview.only_old_charges} older charges that the new card did not download are kept
        {oldest ? `, back to ${oldest}` : ''}.
        {' '}{preview.only_new_charges} recent charges that are only on {maskLabel(preview.new_mask)} stay.
      </p>
      {mismatches.length > 0 && (
        <div className="space-y-2">
          <p className="text-sm text-gray-700">
            These charges sit in the overlapping period and do not match. Waive each one to merge, or discard the merge.
          </p>
          <ul className="space-y-2">
            {mismatches.map((row: any) => (
              <li key={row.id} className="rounded border border-amber-200 bg-white p-2 text-sm">
                <p className="font-medium text-gray-900">
                  {row.merchant || row.bank_description || 'Charge'}
                  {row.posted_at ? ` · ${formatDate(row.posted_at)}` : ''}
                  {row.amount != null ? ` · ${formatCurrency(Number(row.amount))}` : ''}
                </p>
                <p className="text-gray-600">
                  Only on {row.side === 'old' ? maskLabel(preview.old_mask) : maskLabel(preview.new_mask)}
                  {row.bank_description ? `. Bank description: ${row.bank_description}` : ''}
                </p>
                <label className="mt-1 flex items-center gap-2 text-gray-800">
                  <input
                    type="checkbox"
                    checked={waivedSet.has(row.id)}
                    onChange={() => toggle(row.id)}
                  />
                  I reviewed this charge
                </label>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex flex-col gap-2 sm:flex-row">
        <button className="rounded border border-gray-300 bg-white px-4 py-2 text-sm" disabled={busy} onClick={onDiscard}>
          Don't merge
        </button>
        <button
          className="btn-primary"
          disabled={busy || !allWaived}
          onClick={() => onMerge(waived)}
        >
          {busy ? 'Merging...' : 'Merge permanently'}
        </button>
      </div>
    </div>
  )
}

export function StaleAccountPrompt({ account, onReconnect, onChanged, promptNonce = 0 }: StaleAccountPromptProps) {
  const [step, setStep] = useState<Step>('active')
  const [preview, setPreview] = useState<any>(null)
  const [reconnectReason, setReconnectReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dismissed, setDismissed] = useState(false)
  const [mergeDiscarded, setMergeDiscarded] = useState(false)

  const held = account.review_state === 'held'
  const replacement = account.review_state === 'replacement'

  useEffect(() => {
    setStep('active')
    setPreview(null)
    setReconnectReason('')
    setError('')
    setDismissed(false)
    setMergeDiscarded(false)
  }, [account.id, promptNonce])

  useEffect(() => {
    if (!replacement) return
    let cancelled = false
    setBusy(true)
    setError('')
    api.getReplacementPreview(account.id)
      .then((found) => {
        if (cancelled) return
        setPreview(found)
      })
      .catch((err: any) => {
        if (!cancelled) setError(err?.message || 'Could not compare these cards.')
      })
      .finally(() => {
        if (!cancelled) setBusy(false)
      })
    return () => { cancelled = true }
  }, [account.id, replacement])

  if (account.is_owner === false || (dismissed && !held && !replacement)) return null
  if (account.review_state !== 'missing' && !held && !replacement) return null

  const label = maskLabel(account.mask)

  const lookForReplacement = async () => {
    setBusy(true)
    setError('')
    try {
      const found = await api.getReplacementPreview(account.id)
      if (found) {
        setPreview(found)
        setStep('warning')
      } else {
        setReconnectReason(`Reconnect this bank and include the new card. BeeWise will then check it against ${label}.`)
        setStep('reconnect')
      }
    } catch (err: any) {
      setError(err?.message || 'Could not compare these cards.')
    } finally {
      setBusy(false)
    }
  }

  const keepInactive = async () => {
    setBusy(true)
    setError('')
    try {
      await api.keepAccountInactive(account.id)
      setStep('kept')
    } catch (err: any) {
      setError(err?.message || 'Could not update this account.')
    } finally {
      setBusy(false)
    }
  }

  const merge = async (waivedIds: number[]) => {
    if (!preview) return
    setBusy(true)
    setError('')
    try {
      await api.mergeReplacement(preview.old_account_id, preview.new_account_id, waivedIds)
      onChanged()
    } catch (err: any) {
      setError(err?.message || 'The merge did not finish. Nothing was removed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3"
      onClick={(event) => event.stopPropagation()}
    >
      {held && (
        <p className="text-sm text-gray-700">
          The previous Fix for account {label} is in progress. This account stays locked until it is merged with the new card.
        </p>
      )}

      {replacement && (
        <div className="space-y-2">
          <p className="text-sm font-medium text-gray-900">This account is locked until the merge is confirmed.</p>
          {busy && <p className="text-sm text-gray-700">Comparing the two cards...</p>}
          {!busy && !preview && !error && (
            <p className="text-sm text-gray-700">The new card is saved. The comparison will appear here when it is ready.</p>
          )}
          {preview && !mergeDiscarded && (
            <MergeChoice
              preview={preview}
              busy={busy}
              onMerge={merge}
              onDiscard={() => setMergeDiscarded(true)}
            />
          )}
          {mergeDiscarded && (
            <p className="text-sm text-gray-700">
              The merge was discarded. Both cards and their charges stay as they are.
            </p>
          )}
        </div>
      )}

      {!held && !replacement && (
        <p className="text-sm font-medium text-gray-900">This account has stopped updating.</p>
      )}

      {!held && !replacement && step === 'active' && (
        <div className="mt-2 space-y-2">
          <p className="text-sm text-gray-700">Is account {label} still active?</p>
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            <button className="btn-primary" onClick={() => setStep('number')}>Yes, it is still active</button>
            <button className="rounded border border-gray-300 bg-white px-4 py-2 text-sm" onClick={() => setStep('new-card')}>No, it is not active</button>
            <button className="rounded px-4 py-2 text-sm text-gray-600" onClick={() => setDismissed(true)}>Not now</button>
          </div>
        </div>
      )}

      {!held && !replacement && step === 'number' && (
        <div className="mt-2 space-y-2">
          <p className="text-sm text-gray-700">Has the card number changed for account {label}?</p>
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            <button className="btn-primary" disabled={busy} onClick={lookForReplacement}>Yes, the number changed</button>
            <button
              className="rounded border border-gray-300 bg-white px-4 py-2 text-sm"
              onClick={() => {
                setReconnectReason(`Reconnect this bank so account ${label} can update again.`)
                setStep('reconnect')
              }}
            >
              No, it is the same number
            </button>
          </div>
        </div>
      )}

      {!held && !replacement && step === 'new-card' && (
        <div className="mt-2 space-y-2">
          <p className="text-sm text-gray-700">Did you receive a new card or card number for account {label}?</p>
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            <button className="btn-primary" disabled={busy} onClick={lookForReplacement}>Yes</button>
            <button className="rounded border border-gray-300 bg-white px-4 py-2 text-sm" disabled={busy} onClick={keepInactive}>
              No
            </button>
          </div>
        </div>
      )}

      {!held && !replacement && step === 'reconnect' && (
        <div className="mt-2 space-y-2">
          <p className="text-sm text-gray-700">{reconnectReason}</p>
          <button className="btn-primary" onClick={() => onReconnect(account.item_id)}>Reconnect</button>
        </div>
      )}

      {!held && !replacement && step === 'warning' && preview && !mergeDiscarded && (
        <div className="mt-2">
          <MergeChoice
            preview={preview}
            busy={busy}
            onMerge={merge}
            onDiscard={() => setStep('active')}
          />
        </div>
      )}

      {!held && !replacement && step === 'kept' && (
        <div className="mt-2 space-y-2">
          <p className="text-sm text-gray-700">
            Account {label} is marked inactive. The account and all of its transactions stay in BeeWise.
          </p>
          <button className="btn-primary" onClick={onChanged}>Done</button>
        </div>
      )}

      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
    </div>
  )
}
