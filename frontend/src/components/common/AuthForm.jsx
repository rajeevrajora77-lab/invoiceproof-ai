import { useState } from 'react'

import ErrorBanner from './ErrorBanner'
import Field from './Field'
import { PRIMARY_BUTTON } from './styles'

export default function AuthForm({ title, notice, fields, submitLabel, onSubmit, footer }) {
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event) {
    event.preventDefault()
    const body = Object.fromEntries(new FormData(event.currentTarget))
    setError(null)
    setBusy(true)
    try {
      await onSubmit(body)
    } catch (failure) {
      setError(failure)
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 p-4 text-slate-900">
      <div className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-6">
        <p className="text-sm font-medium text-teal-800">InvoiceProof AI</p>
        <h1 className="mt-1 mb-5 text-xl font-semibold">{title}</h1>
        <form onSubmit={handleSubmit} className="space-y-4">
          {notice && !error && <p className="text-sm text-slate-700">{notice}</p>}
          <ErrorBanner error={error} />
          {fields.map((field) => (
            <Field key={field.name} required {...field} />
          ))}
          <button
            disabled={busy}
            className={`w-full ${PRIMARY_BUTTON}`}
          >
            {busy ? 'Please wait…' : submitLabel}
          </button>
        </form>
        <p className="mt-5 text-sm text-slate-700">{footer}</p>
      </div>
    </main>
  )
}
