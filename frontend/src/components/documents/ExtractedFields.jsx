import { useEffect, useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import {
  EXTRACTABLE_CATEGORIES,
  EXTRACTED_FIELDS,
  formatDate,
  formatMoney,
  REVIEW_REASONS,
  REVIEWED_STATUSES,
} from '../../format'
import ErrorBanner from '../common/ErrorBanner'
import StatusBadge from '../common/StatusBadge'
import FieldEditor from './FieldEditor'
import LineItemsEditor from './LineItemsEditor'

// An invoice has either CGST and SGST, or IGST, so an absent one is not worth a row.
const SHOWN_ONLY_WHEN_PRESENT = ['cgst_amount', 'sgst_amount', 'igst_amount']

export default function ExtractedFields({ document, currency, readOnly, onShowPage, onReviewed }) {
  const { request, session } = useAuth()
  const [items, setItems] = useState(null)
  const [error, setError] = useState(null)
  const [version, setVersion] = useState(0)
  const [onlyWaiting, setOnlyWaiting] = useState(false)
  const [editingRows, setEditingRows] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    request(`/documents/${document.id}/extracted-fields`, { signal: controller.signal })
      .then((data) => setItems(data.items))
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure)
      })
    return () => controller.abort()
  }, [request, document.id, version])

  async function review(item, action, body) {
    try {
      const updated = await request(`/extracted-fields/${item.id}/${action}`, {
        method: action === 'confirm' ? 'POST' : 'PATCH',
        body: { ...body, extraction_run_id: item.extraction_run_id },
      })
      setItems((current) => current.map((other) => (other.id === updated.id ? updated : other)))
      onReviewed()
    } catch (failure) {
      // Show the value that replaced the one on the screen.
      if (failure.code === 'FIELD_CHANGED') setVersion((current) => current + 1)
      throw failure
    }
  }

  const lineItems = items?.find((item) => item.field_name === 'line_items')
  const allRows = Object.keys(EXTRACTED_FIELDS)
    .map((name) => items?.find((item) => item.field_name === name))
    .filter(
      (item) =>
        item &&
        (item.effective_value !== null ||
          item.review_reasons.length > 0 ||
          REVIEWED_STATUSES.includes(item.review_status) ||
          !SHOWN_ONLY_WHEN_PRESENT.includes(item.field_name)),
    )
  const counted = lineItems ? [...allRows, lineItems] : allRows
  const waiting = counted.filter((item) => item.review_status === 'needs_review').length
  const reviewed = counted.filter((item) => REVIEWED_STATUSES.includes(item.review_status)).length
  const shown = (item) => !onlyWaiting || item.review_status === 'needs_review'
  const rows = allRows.filter(shown)
  const actions = !readOnly && { onReview: review }
  const me = session?.user?.id
  const labels = {
    ...EXTRACTED_FIELDS,
    document_date: EXTRACTABLE_CATEGORIES[document.category] ?? EXTRACTED_FIELDS.document_date,
  }
  return (
    <section aria-label={`Extracted fields of ${document.original_filename}`} className="min-w-0">
      <h2 className="text-lg font-semibold">Extracted from {document.original_filename}</h2>
      <p className="mb-3 text-sm text-slate-700">
        Check these against the original. Confidence is the AI&apos;s own estimate, not proof.
      </p>
      <ErrorBanner error={error} />
      {!items && !error && <p role="status">Loading extracted fields…</p>}
      {items && (
        <div className="mb-3 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
          <p role="status" className="font-medium">
            {waiting === 1 ? '1 field needs review' : `${waiting} fields need review`}, {reviewed}{' '}
            reviewed
          </p>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={onlyWaiting}
              onChange={(event) => setOnlyWaiting(event.target.checked)}
            />
            Show only fields that need review
          </label>
        </div>
      )}
      {items && (
        <Table
          headings={[
            'Field',
            'Value',
            'Page',
            'Confidence',
            'Review',
            ...(actions ? ['Actions'] : []),
          ]}
        >
          {rows.map((item) => (
            <tr key={item.id} className="*:px-4 *:py-3">
              <th scope="row" className="font-medium">
                {labels[item.field_name]}
              </th>
              <td>
                <Value item={item} currency={currency} />
              </td>
              <SourceCells item={item} me={me} onShowPage={onShowPage} />
              {actions && (
                <td>
                  <FieldEditor item={item} label={labels[item.field_name]} {...actions} />
                </td>
              )}
            </tr>
          ))}
          {lineItems && shown(lineItems) && (
            <tr className="*:px-4 *:py-3">
              <th scope="row" className="font-medium">
                Line items
              </th>
              <td>
                {lineItems.effective_value?.length ??
                  (isRejected(lineItems) ? <Rejected /> : <NotFound />)}
              </td>
              <SourceCells item={lineItems} me={me} onShowPage={onShowPage} />
              {actions && (
                <td>
                  <FieldEditor
                    item={lineItems}
                    label="Line items"
                    onEditRows={() => setEditingRows(true)}
                    {...actions}
                  />
                </td>
              )}
            </tr>
          )}
        </Table>
      )}
      {lineItems && actions && editingRows && (
        <div className="mt-4">
          <LineItemsEditor item={lineItems} onDone={() => setEditingRows(false)} {...actions} />
        </div>
      )}
      {lineItems?.effective_value && !(actions && editingRows) && (
        <div className="mt-4">
          <Table headings={['Description', 'Quantity', 'Rate', 'Amount', 'Page']}>
            {lineItems.effective_value.map((row, index) => (
              <tr key={index} className="*:px-4 *:py-3">
                <td>{row.description ?? <NotFound />}</td>
                <td>{row.quantity ?? <NotFound />}</td>
                <td>{row.rate ?? <NotFound />}</td>
                <td>{row.amount === null ? <NotFound /> : formatMoney(row.amount, currency)}</td>
                <td>{row.page_number}</td>
              </tr>
            ))}
          </Table>
        </div>
      )}
    </section>
  )
}

function Table({ headings, children }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-slate-600">
          <tr className="*:px-4 *:py-3 *:font-medium">
            {headings.map((heading) => (
              <th key={heading}>{heading}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
    </div>
  )
}

function isRejected(item) {
  return item.review_status === 'corrected' && item.effective_value === null
}

function display(value, type, currency) {
  return type === 'decimal' && value !== null && value !== undefined
    ? formatMoney(value, currency)
    : value
}

function Value({ item, currency }) {
  const { effective_value: value, value_type: type, source_text: source } = item
  const shown = display(value, type, currency)
  const corrected = item.review_status === 'corrected'
  const original = display(item.extracted_value, type, currency)
  return (
    <>
      <p className="break-words">{shown ?? (corrected ? <Rejected /> : <NotFound />)}</p>
      {corrected && <p className="text-xs text-slate-600">AI read {original ?? 'nothing'}</p>}
      {source && source !== shown && (
        <p className="text-xs text-slate-600">
          {item.extraction_method === 'computed' ? 'Added up from' : 'Printed as'} {source}
        </p>
      )}
    </>
  )
}

function SourceCells({ item, me, onShowPage }) {
  const page = item.page_number
  return (
    <>
      <td>
        {page && onShowPage ? (
          <button
            className="text-teal-800 underline"
            aria-label={`Show page ${page} of the original`}
            onClick={() => onShowPage(page)}
          >
            {page}
          </button>
        ) : (
          (page ?? '–')
        )}
      </td>
      <td>
        {item.confidence_score === null ? '–' : `${Math.round(item.confidence_score * 100)}%`}
      </td>
      <td>
        <StatusBadge status={item.review_status} />
        {item.reviewed_at && (
          <p className="mt-1 text-xs text-slate-600">
            by {item.reviewed_by === me ? 'you' : 'a team member'}, {formatDate(item.reviewed_at)}
          </p>
        )}
        {item.review_reasons.map((reason) => (
          <p key={reason} className="mt-1 text-xs text-amber-800">
            {REVIEW_REASONS[reason] ?? reason}
          </p>
        ))}
      </td>
    </>
  )
}

function NotFound() {
  return <span className="text-slate-600 italic">Not found</span>
}

function Rejected() {
  return <span className="text-slate-600 italic">Rejected</span>
}
