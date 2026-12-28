import { useState } from 'react'

import { toDecimalText } from '../../format'
import ErrorBanner from '../common/ErrorBanner'
import { INPUT, SECONDARY_BUTTON } from '../common/styles'
import { Buttons, NoteInput } from './FieldEditor'

const COLUMNS = [
  ['description', 'description'],
  ['quantity', 'quantity'],
  ['rate', 'rate'],
  ['amount', 'amount'],
]
const BLANK = { description: '', quantity: '', rate: '', amount: '', page_number: null }

/** Edit, add and remove rows, then save the whole table as one correction. */
export default function LineItemsEditor({ item, onReview, onDone }) {
  const [rows, setRows] = useState(() =>
    (item.effective_value?.length ? item.effective_value : [BLANK]).map((row) => ({
      description: row.description ?? '',
      quantity: row.quantity ?? '',
      rate: row.rate ?? '',
      amount: row.amount ?? '',
      page_number: row.page_number ?? null,
    })),
  )
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  function change(index, key, value) {
    setRows((current) => current.map((row, at) => (at === index ? { ...row, [key]: value } : row)))
  }

  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    const value = rows.map((row) => ({
      description: row.description,
      quantity: row.quantity.trim().replace(/[\s,]/g, '') || null,
      rate: toDecimalText(row.rate) || null,
      amount: toDecimalText(row.amount) || null,
      page_number: row.page_number,
    }))
    try {
      await onReview(item, 'correct', { override_value: value, note: note.trim() || null })
      onDone()
    } catch (failure) {
      setError(failure)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={save} aria-label="Edit line items" className="space-y-3">
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-slate-600">
            <tr className="*:px-3 *:py-2 *:font-medium">
              <th>Description</th>
              <th>Quantity</th>
              <th>Rate</th>
              <th>Amount</th>
              <th>
                <span className="sr-only">Remove</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((row, index) => (
              <tr key={index} className="*:px-3 *:py-2">
                {COLUMNS.map(([key, name]) => (
                  <td key={key}>
                    <input
                      aria-label={`Row ${index + 1} ${name}`}
                      className={`w-full min-w-24 ${INPUT}`}
                      inputMode={key === 'description' ? undefined : 'decimal'}
                      value={row[key]}
                      onChange={(event) => change(index, key, event.target.value)}
                    />
                  </td>
                ))}
                <td>
                  <button
                    type="button"
                    className={SECONDARY_BUTTON}
                    disabled={rows.length === 1}
                    aria-label={`Remove row ${index + 1}`}
                    onClick={() => setRows((current) => current.filter((_, at) => at !== index))}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button
        type="button"
        className={SECONDARY_BUTTON}
        onClick={() => setRows((current) => [...current, BLANK])}
      >
        Add row
      </button>
      <NoteInput label="Note for line items (optional)" note={note} onChange={setNote} />
      <ErrorBanner error={error} />
      <Buttons busy={busy} submit="Save rows" onCancel={onDone} />
    </form>
  )
}
