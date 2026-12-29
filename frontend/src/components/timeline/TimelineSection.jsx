import { useEffect, useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import { formatMoney } from '../../format'
import ErrorBanner from '../common/ErrorBanner'
import StatusBadge from '../common/StatusBadge'

const EVENT_LABELS = {
  order: 'Purchase order',
  dispatch: 'Dispatched',
  delivery: 'Delivered',
  invoice: 'Invoice issued',
  due: 'Payment due',
  acceptance: 'Accepted',
  payment: 'Payment recorded',
}

export default function TimelineSection({ transactionId, currency, refreshKey, onShowPage }) {
  const { request } = useAuth()
  const [timeline, setTimeline] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    request(`/transactions/${transactionId}/timeline`, { signal: controller.signal })
      .then((data) => {
        setTimeline(data)
        setError(null)
      })
      .catch((failure) => {
        if (controller.signal.aborted) return
        setError(failure)
      })
    return () => controller.abort()
  }, [request, transactionId, refreshKey])

  const events = timeline?.events ?? []
  const undated = timeline?.undated_events ?? []

  return (
    <section className="mt-8" aria-labelledby="timeline-heading">
      <h2 id="timeline-heading" className="mb-3 text-lg font-semibold">
        Timeline
      </h2>
      <ErrorBanner error={error} />
      {!timeline && !error && <p role="status">Loading timeline…</p>}
      {timeline && events.length === 0 && undated.length === 0 && (
        <p className="text-slate-700">No timeline events yet. Extract documents to populate dates.</p>
      )}
      {events.length > 0 && (
        <ol className="divide-y divide-slate-200 rounded-md border border-slate-200 bg-white">
          {events.map((event) => (
            <li
              key={`${event.event_type}-${event.source_document_id}-${event.event_date}-${event.number ?? ''}`}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm"
            >
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-mono text-slate-700">{event.event_date}</span>
                <span className="font-medium text-slate-900">
                  {EVENT_LABELS[event.event_type] ?? event.event_type}
                </span>
                {event.number && <span className="text-slate-600">{event.number}</span>}
                {event.amount && (
                  <span className="font-medium text-slate-800">
                    {formatMoney(event.amount, currency)}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-3">
                <StatusBadge status={event.date_status} />
                {event.page_number && onShowPage && (
                  <button
                    type="button"
                    className="text-teal-800 underline"
                    onClick={() => onShowPage(event.source_document_id, event.page_number)}
                  >
                    Page {event.page_number}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
      {undated.length > 0 && (
        <div className="mt-3 rounded-md border border-slate-200 bg-slate-50 px-4 py-3 text-sm">
          <p className="mb-2 font-medium text-slate-800">Undated events</p>
          <ul className="space-y-1">
            {undated.map((event) => (
              <li
                key={`undated-${event.event_type}-${event.source_document_id}-${event.number ?? ''}`}
                className="flex flex-wrap items-center justify-between gap-2"
              >
                <span>
                  {EVENT_LABELS[event.event_type] ?? event.event_type}
                  {event.number ? ` — ${event.number}` : ''}
                </span>
                <StatusBadge status={event.date_status} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
