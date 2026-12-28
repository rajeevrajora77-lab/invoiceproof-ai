import { useState } from 'react'

import { toDecimalText } from '../../format'
import ErrorBanner from '../common/ErrorBanner'
import { INPUT, PRIMARY_BUTTON, SECONDARY_BUTTON } from '../common/styles'

/** Confirm, edit or reject one extracted field. */
export default function FieldEditor({ item, label, onReview, onEditRows }) {
  const [mode, setMode] = useState(null)
  const [value, setValue] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  function start(next) {
    setMode(next)
    setError(null)
    setNote('')
    setValue(item.effective_value ?? '')
  }

  async function send(action, body) {
    setBusy(true)
    setError(null)
    try {
      await onReview(item, action, body)
      setMode(null)
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  function save(event) {
    event.preventDefault()
    const typed = item.value_type === 'decimal' ? toDecimalText(value) : value
    send('correct', { override_value: typed, note: note.trim() || null })
  }

  function reject(event) {
    event.preventDefault()
    if (!note.trim()) {
      setError({ message: 'Say why the value is rejected.' })
      return
    }
    send('correct', { override_value: null, note: note.trim() })
  }

  return (
    <div className="min-w-48 space-y-2">
      {mode === null && (
        <div className="flex flex-wrap gap-2">
          <button
            className={SECONDARY_BUTTON}
            disabled={busy}
            aria-label={`Confirm ${label}`}
            onClick={() => send('confirm', {})}
          >
            Confirm
          </button>
          <button
            className={SECONDARY_BUTTON}
            disabled={busy}
            aria-label={`Edit ${label}`}
            onClick={() => (onEditRows ? onEditRows() : start('edit'))}
          >
            Edit
          </button>
          <button
            className={SECONDARY_BUTTON}
            disabled={busy}
            aria-label={`Reject ${label}`}
            onClick={() => start('reject')}
          >
            Reject
          </button>
        </div>
      )}
      {mode === 'edit' && (
        <form onSubmit={save} className="space-y-2">
          <input
            aria-label={`New value for ${label}`}
            className={`w-full ${INPUT}`}
            type={item.value_type === 'date' ? 'date' : 'text'}
            inputMode={item.value_type === 'decimal' ? 'decimal' : undefined}
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
          <NoteInput label={`Note for ${label} (optional)`} note={note} onChange={setNote} />
          <Buttons busy={busy} submit="Save" onCancel={() => setMode(null)} />
        </form>
      )}
      {mode === 'reject' && (
        <form onSubmit={reject} className="space-y-2">
          <NoteInput label={`Reason for rejecting ${label}`} note={note} onChange={setNote} />
          <Buttons busy={busy} submit="Reject value" onCancel={() => setMode(null)} />
        </form>
      )}
      <ErrorBanner error={error} />
    </div>
  )
}

export function NoteInput({ label, note, onChange }) {
  return (
    <input
      aria-label={label}
      placeholder={label}
      maxLength={500}
      className={`w-full ${INPUT}`}
      value={note}
      onChange={(event) => onChange(event.target.value)}
    />
  )
}

export function Buttons({ busy, submit, onCancel }) {
  return (
    <div className="flex gap-2">
      <button type="submit" className={PRIMARY_BUTTON} disabled={busy}>
        {submit}
      </button>
      <button type="button" className={SECONDARY_BUTTON} disabled={busy} onClick={onCancel}>
        Cancel
      </button>
    </div>
  )
}
