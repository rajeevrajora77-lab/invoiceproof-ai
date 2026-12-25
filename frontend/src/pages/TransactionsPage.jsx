import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import ErrorBanner from '../components/common/ErrorBanner'
import StatusBadge from '../components/common/StatusBadge'
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from '../components/common/styles'
import { useAuth } from '../context/AuthContext'
import { formatDate, formatMoney, TRANSACTION_TYPES } from '../format'

const PAGE_SIZE = 20

export default function TransactionsPage() {
  const { request } = useAuth()
  const [page, setPage] = useState(1)
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    request(`/transactions?page=${page}&limit=${PAGE_SIZE}`, { signal: controller.signal })
      .then((result) => {
        setData(result)
        setError(null)
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure)
      })
    return () => controller.abort()
  }, [request, page])

  return (
    <>
      <div className="mb-4 flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Transactions</h1>
        <Link to="/transactions/new" className={PRIMARY_BUTTON}>
          New transaction
        </Link>
      </div>
      <ErrorBanner error={error} />
      {!data && !error && <p role="status">Loading transactions…</p>}
      {data?.total === 0 && (
        <p className="rounded-lg border border-slate-200 bg-white p-8 text-center text-slate-700">
          No transactions yet.
        </p>
      )}
      {data?.total > 0 && (
        <>
          <TransactionTable items={data.items} />
          <Pagination page={data.page} total={data.total} onChange={setPage} />
        </>
      )}
    </>
  )
}

function TransactionTable({ items }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-slate-600">
          <tr className="*:px-4 *:py-3 *:font-medium *:whitespace-nowrap">
            <th>Invoice</th>
            <th>Type</th>
            <th className="text-right">Expected amount</th>
            <th>Status</th>
            <th className="text-right">Documents</th>
            <th className="text-right">Open discrepancies</th>
            <th>Created</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {items.map((item) => (
            <tr key={item.id} className="*:px-4 *:py-3">
              <td className="font-medium whitespace-nowrap">
                <Link to={`/transactions/${item.id}`} className="text-teal-800 underline">
                  {item.invoice_reference ?? 'No reference'}
                </Link>
              </td>
              <td className="whitespace-nowrap">{TRANSACTION_TYPES[item.transaction_type]}</td>
              <td className="text-right whitespace-nowrap tabular-nums">
                {formatMoney(item.expected_amount, item.currency)}
              </td>
              <td>
                <StatusBadge status={item.status} />
              </td>
              <td className="text-right tabular-nums">{item.document_count}</td>
              <td className="text-right tabular-nums">{item.open_discrepancies}</td>
              <td className="whitespace-nowrap">{formatDate(item.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Pagination({ page, total, onChange }) {
  const pages = Math.ceil(total / PAGE_SIZE)
  if (pages <= 1) return null
  return (
    <nav aria-label="Pages" className="mt-4 flex items-center justify-between text-sm">
      <button className={SECONDARY_BUTTON} disabled={page <= 1} onClick={() => onChange(page - 1)}>
        Previous
      </button>
      <span>
        Page {page} of {pages}
      </span>
      <button className={SECONDARY_BUTTON} disabled={page >= pages} onClick={() => onChange(page + 1)}>
        Next
      </button>
    </nav>
  )
}
