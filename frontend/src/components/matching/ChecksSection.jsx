import { useEffect, useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import { DOCUMENT_CATEGORIES, formatDateTime, formatMoney, OUTCOMES } from '../../format'
import ErrorBanner from '../common/ErrorBanner'
import StatusBadge from '../common/StatusBadge'
import { PRIMARY_BUTTON } from '../common/styles'
import ComparedValues from './ComparedValues'
import DiscrepancyCard from './DiscrepancyCard'

const CLOSED = ['resolved', 'dismissed']

/** The checks between the documents: run them, read the results and decide about problems. */
export default function ChecksSection({ transaction, documents, readOnly, onChanged, onShowPage }) {
  const { request } = useAuth()
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const path = `/transactions/${transaction.id}`

  // The page passes a new list of documents after every change, so the results stay current.
  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal }
    Promise.all([
      request(`${path}/validation-summary`, options),
      request(`${path}/discrepancies`, options),
      request(`${path}/checklist`, options),
    ])
      .then(([summary, found, checklist]) => {
        setData({ summary, discrepancies: found.items, checklist })
        setError(null)
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure)
      })
    return () => controller.abort()
  }, [request, path, documents])

  async function runChecks() {
    setBusy(true)
    setError(null)
    try {
      await request(`${path}/match`, { method: 'POST' })
      await onChanged()
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  async function decide(item, status, note) {
    try {
      await request(`/discrepancies/${item.id}`, {
        method: 'PATCH',
        body: { status, resolution_note: note, version: item.version },
      })
    } catch (failure) {
      // Show what replaced the version on the screen.
      if (failure.code === 'DISCREPANCY_CHANGED') await onChanged()
      throw failure
    }
    await onChanged()
  }

  const processing = documents.some((item) => item.processing_status === 'processing')
  const hasRun = Boolean(data?.summary.matched_at)
  const shared = { currency: transaction.currency, documents, onShowPage }
  const open = data?.discrepancies.filter((item) => !CLOSED.includes(item.status)) ?? []
  const closed = data?.discrepancies.filter((item) => CLOSED.includes(item.status)) ?? []
  // The rest needs no decision: it matches, or there was nothing to compare.
  const others = data?.summary.checks.filter((item) => !item.needs_decision) ?? []
  return (
    <section aria-label="Checks" className="mt-8">
      <div className="mb-3 flex flex-wrap items-center gap-4">
        <h2 className="text-lg font-semibold">Checks</h2>
        {!readOnly && (
          <button
            className={PRIMARY_BUTTON}
            disabled={busy || processing || documents.length === 0}
            onClick={runChecks}
          >
            {busy ? 'Checking…' : hasRun ? 'Run checks again' : 'Run checks'}
          </button>
        )}
        {hasRun && (
          <p className="text-sm text-slate-700">
            Last run {formatDateTime(data.summary.matched_at)}
          </p>
        )}
      </div>
      <p className="mb-3 text-sm text-slate-700">
        Compares the purchase order, invoice, delivery challans and payment proofs. Units such as Nos
        or Kg are not compared.
      </p>
      <ErrorBanner error={error} />
      {!data && !error && <p role="status">Loading checks…</p>}
      {data?.summary.is_stale && (
        <p
          role="status"
          className="mb-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
        >
          Something changed after this run. Run the checks again.
        </p>
      )}
      {data && <Checklist checklist={data.checklist} />}
      {hasRun && (
        <>
          <PaymentSummary summary={data.summary} currency={transaction.currency} />
          <dl className="my-4 flex flex-wrap gap-3 text-sm">
            {Object.entries(OUTCOMES).map(([outcome, label]) => (
              <div
                key={outcome}
                className="min-w-28 rounded-lg border border-slate-200 bg-white px-4 py-2"
              >
                <dt className="text-slate-600">{label}</dt>
                <dd className="text-xl font-semibold">{data.summary.counts[outcome]}</dd>
              </div>
            ))}
          </dl>
          <h3 className="mb-2 font-semibold">Problems to decide ({open.length})</h3>
          {open.length === 0 && (
            <p className="text-sm text-slate-700">No open problems in the checks that were run.</p>
          )}
          <ul className="space-y-3">
            {open.map((item) => (
              <DiscrepancyCard
                key={item.id}
                item={item}
                onDecide={readOnly ? null : decide}
                {...shared}
              />
            ))}
          </ul>
          {closed.length > 0 && (
            <details className="mt-4">
              <summary className="cursor-pointer font-medium">
                Resolved or dismissed ({closed.length})
              </summary>
              <ul className="mt-3 space-y-3">
                {closed.map((item) => (
                  <DiscrepancyCard
                    key={item.id}
                    item={item}
                    onDecide={readOnly ? null : decide}
                    {...shared}
                  />
                ))}
              </ul>
            </details>
          )}
          <details className="mt-4">
            <summary className="cursor-pointer font-medium">Other checks ({others.length})</summary>
            <ul className="mt-3 divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white text-sm">
              {others.map((item) => (
                <li key={item.key} className="space-y-1 px-4 py-3">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {item.label} <StatusBadge status={item.outcome} />
                  </p>
                  <p>{item.explanation}</p>
                  {item.outcome === 'matching' && !item.is_reviewed && (
                    <p className="text-xs text-slate-600">
                      Based on AI values that nobody has confirmed yet.
                    </p>
                  )}
                  <ComparedValues values={item.compared_values} {...shared} />
                </li>
              ))}
            </ul>
          </details>
        </>
      )}
    </section>
  )
}

function PaymentSummary({ summary, currency }) {
  const amounts = {
    'Invoice total': summary.summary_invoice_total,
    Paid: summary.summary_total_paid,
    'Still due': summary.summary_balance_due,
  }
  return (
    <dl
      aria-label="Payment summary"
      className="mt-4 flex flex-wrap gap-x-10 gap-y-2 rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm"
    >
      {Object.entries(amounts).map(([label, amount]) => (
        <div key={label}>
          <dt className="text-slate-600">{label}</dt>
          {/* Null means that it is not certain. It never means zero. */}
          <dd className="font-semibold">
            {amount === null ? 'Not known' : formatMoney(amount, currency)}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function Checklist({ checklist }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm">
      <h3 className="font-semibold">Document checklist</h3>
      <ul className="my-2 flex flex-wrap gap-x-8 gap-y-2">
        {checklist.items.map((item) => (
          <li key={item.category} className="flex items-center gap-2">
            {DOCUMENT_CATEGORIES[item.category]}
            {!item.required && ' (optional)'}
            <StatusBadge status={item.state} />
          </li>
        ))}
      </ul>
      <p className="text-xs text-slate-600">{checklist.disclaimer}</p>
    </div>
  )
}
