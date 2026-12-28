import { useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import { formatDate } from '../../format'
import ErrorBanner from '../common/ErrorBanner'
import StatusBadge from '../common/StatusBadge'
import { SECONDARY_BUTTON } from '../common/styles'
import { Buttons, NoteInput } from '../documents/FieldEditor'
import ComparedValues from './ComparedValues'

const DECISIONS = { resolved: 'Resolve', dismissed: 'Dismiss' }

/** One problem that the checks found, and what people decided about it. */
export default function DiscrepancyCard({ item, onDecide, ...shared }) {
  const { session } = useAuth()
  const [decision, setDecision] = useState(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const closed = item.status in DECISIONS

  function start(next) {
    setDecision(next)
    setNote('')
    setError(null)
  }

  async function send(status, text) {
    setBusy(true)
    setError(null)
    try {
      await onDecide(item, status, text)
      setDecision(null)
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  function submit(event) {
    event.preventDefault()
    if (!note.trim()) {
      setError({ message: 'Write a note that explains the decision.' })
      return
    }
    send(decision, note.trim())
  }

  const change = (status, label) => (
    <button
      className={SECONDARY_BUTTON}
      disabled={busy}
      aria-label={`${label}: ${item.label}`}
      onClick={() => (status in DECISIONS ? start(status) : send(status, null))}
    >
      {label}
    </button>
  )
  return (
    <li className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="font-semibold">{item.label}</h4>
        <StatusBadge status={item.severity} />
        <StatusBadge status={item.status} />
      </div>
      <p>{item.explanation}</p>
      {!item.found_in_last_run && (
        <p className="text-slate-700">
          The last run no longer found this.{!closed && ' Resolve it if it is settled.'}
        </p>
      )}
      <ComparedValues values={item.compared_values} {...shared} />
      {item.resolution_note && (
        <p className="text-slate-700">
          {closed ? 'Note' : 'Earlier note'}: {item.resolution_note} (
          {item.reviewed_by === session?.user?.id ? 'you' : 'a team member'},{' '}
          {formatDate(item.reviewed_at)})
        </p>
      )}
      {onDecide && !decision && (
        <div className="flex flex-wrap gap-2">
          {closed ? (
            change('open', 'Open again')
          ) : (
            <>
              {change('resolved', 'Resolve')}
              {change('dismissed', 'Dismiss')}
              {item.status === 'open' && change('under_review', 'Under review')}
            </>
          )}
        </div>
      )}
      {decision && (
        <form onSubmit={submit} className="max-w-xl space-y-2">
          <NoteInput label={`Why? Note for: ${item.label}`} note={note} onChange={setNote} />
          <Buttons
            busy={busy}
            submit={DECISIONS[decision]}
            onCancel={() => setDecision(null)}
          />
        </form>
      )}
      <ErrorBanner error={error} />
    </li>
  )
}
