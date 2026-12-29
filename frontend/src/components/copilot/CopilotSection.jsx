import { useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import ErrorBanner from '../common/ErrorBanner'
import { INPUT, PRIMARY_BUTTON, SECONDARY_BUTTON, SELECT } from '../common/styles'

export default function CopilotSection({ transactionId }) {
  const { request } = useAuth()
  const [draftType, setDraftType] = useState('clarification')
  const [tone, setTone] = useState('polite')
  const [focusNote, setFocusNote] = useState('')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState('')
  const [error, setError] = useState(null)

  async function generate(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setCopied(false)
    setCopyError('')
    try {
      const result = await request(`/transactions/${transactionId}/copilot/draft`, {
        method: 'POST',
        body: {
          draft_type: draftType,
          tone,
          focus_note: focusNote.trim() || null,
        },
      })
      setSubject(result.subject)
      setBody(result.body)
      setNotice(result.notice)
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  async function copyDraft() {
    setCopyError('')
    if (!navigator.clipboard?.writeText) {
      setCopied(false)
      setCopyError('Could not copy automatically. Select the text and copy manually.')
      return
    }
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`)
      setCopied(true)
    } catch {
      setCopied(false)
      setCopyError('Could not copy automatically. Select the text and copy manually.')
    }
  }

  return (
    <section className="mt-8" aria-labelledby="copilot-heading">
      <h2 id="copilot-heading" className="mb-1 text-lg font-semibold">
        Message draft
      </h2>
      <p className="mb-3 text-sm text-slate-600">
        Drafts are never sent automatically. Review and edit before copying.
      </p>
      <ErrorBanner error={error} />
      <form
        onSubmit={generate}
        className="mt-2 grid gap-3 rounded-md border border-slate-200 bg-white p-4 sm:grid-cols-2"
      >
        <label className="text-sm">
          <span className="mb-1 block font-medium text-slate-700">Purpose</span>
          <select
            className={`w-full ${SELECT}`}
            value={draftType}
            onChange={(event) => setDraftType(event.target.value)}
          >
            <option value="clarification">Clarification</option>
            <option value="payment_follow_up">Payment follow-up</option>
          </select>
        </label>
        <label className="text-sm">
          <span className="mb-1 block font-medium text-slate-700">Tone</span>
          <select
            className={`w-full ${SELECT}`}
            value={tone}
            onChange={(event) => setTone(event.target.value)}
          >
            <option value="polite">Polite</option>
            <option value="neutral">Neutral</option>
            <option value="firm">Firm</option>
          </select>
        </label>
        <label className="text-sm sm:col-span-2">
          <span className="mb-1 block font-medium text-slate-700">Focus note (optional)</span>
          <input
            type="text"
            maxLength={500}
            className={`w-full ${INPUT}`}
            value={focusNote}
            onChange={(event) => setFocusNote(event.target.value)}
            placeholder="e.g. Confirm the revised quantity on invoice INV-104"
          />
        </label>
        <div className="sm:col-span-2">
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            {busy ? 'Drafting…' : 'Generate draft'}
          </button>
        </div>
      </form>
      {(subject || body) && (
        <div className="mt-3 space-y-3 rounded-md border border-amber-300 bg-amber-50 p-4 text-sm">
          <p className="font-medium text-amber-900">{notice}</p>
          <label className="block">
            <span className="mb-1 block font-medium text-slate-700">Subject</span>
            <input
              type="text"
              className={`w-full ${INPUT}`}
              value={subject}
              onChange={(event) => {
                setSubject(event.target.value)
                setCopied(false)
                setCopyError('')
              }}
            />
          </label>
          <label className="block">
            <span className="mb-1 block font-medium text-slate-700">Body</span>
            <textarea
              rows={7}
              className={`w-full ${INPUT}`}
              value={body}
              onChange={(event) => {
                setBody(event.target.value)
                setCopied(false)
                setCopyError('')
              }}
            />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className={SECONDARY_BUTTON} onClick={copyDraft}>
              {copied ? 'Copied' : 'Copy message'}
            </button>
            {copyError && <span className="text-amber-900">{copyError}</span>}
          </div>
        </div>
      )}
    </section>
  )
}
