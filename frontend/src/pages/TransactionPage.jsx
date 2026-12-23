import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'

import ErrorBanner from '../components/common/ErrorBanner'
import StatusBadge from '../components/common/StatusBadge'
import DocumentTable from '../components/documents/DocumentTable'
import UploadForm from '../components/documents/UploadForm'
import { useAuth } from '../context/AuthContext'
import { formatMoney, TRANSACTION_TYPES } from '../format'

export default function TransactionPage() {
  const { transactionId } = useParams()
  const { request } = useAuth()
  const [transaction, setTransaction] = useState(null)
  const [documents, setDocuments] = useState([])
  const [error, setError] = useState(null)

  const load = useCallback(
    async (signal) => {
      try {
        const [detail, files] = await Promise.all([
          request(`/transactions/${transactionId}`, { signal }),
          request(`/transactions/${transactionId}/documents`, { signal }),
        ])
        setTransaction(detail)
        setDocuments(files)
        setError(null)
      } catch (failure) {
        if (!signal?.aborted) setError(failure)
      }
    },
    [request, transactionId],
  )

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  async function changeCategory({ id }, category) {
    try {
      const updated = await request(`/documents/${id}/classification`, {
        method: 'PATCH',
        body: { category },
      })
      setDocuments((current) => current.map((item) => (item.id === id ? updated : item)))
      setError(null)
    } catch (failure) {
      setError(failure)
    }
  }

  async function fetchFileUrl({ id }, disposition) {
    const path = `/documents/${id}/download?disposition=${disposition}`
    const url = URL.createObjectURL(await request(path, { asBlob: true }))
    // Give the browser time to read the file before its memory is released.
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
    return url
  }

  async function openFile(item) {
    // The tab is opened during the click. Browsers block one that is opened later.
    const tab = window.open('', '_blank')
    try {
      const url = await fetchFileUrl(item, 'inline')
      if (tab) tab.location.href = url
    } catch (failure) {
      tab?.close()
      setError(failure)
    }
  }

  async function downloadFile(item) {
    try {
      const link = document.createElement('a')
      link.href = await fetchFileUrl(item, 'attachment')
      link.download = item.original_filename
      link.click()
    } catch (failure) {
      setError(failure)
    }
  }

  const archived = transaction?.status === 'archived'
  return (
    <>
      <Link to="/transactions" className="text-sm text-teal-800 underline">
        All transactions
      </Link>
      <div className="mt-2">
        <ErrorBanner error={error} />
      </div>
      {!transaction && !error && <p role="status">Loading transaction…</p>}
      {transaction && (
        <>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-semibold">
              {transaction.invoice_reference ?? 'No reference'}
            </h1>
            <StatusBadge status={transaction.status} />
          </div>
          <dl className="mt-3 mb-6 flex flex-wrap gap-x-10 gap-y-3 text-sm">
            <Fact label="Buyer" value={transaction.buyer.name} />
            <Fact label="Type" value={TRANSACTION_TYPES[transaction.transaction_type]} />
            <Fact
              label="Expected amount"
              value={formatMoney(transaction.expected_amount, transaction.currency)}
            />
            {transaction.notes && <Fact label="Notes" value={transaction.notes} />}
          </dl>
          <h2 className="mb-3 text-lg font-semibold">Documents</h2>
          {!archived && <UploadForm transactionId={transactionId} onUploaded={() => load()} />}
          {documents.length > 0 ? (
            <DocumentTable
              documents={documents}
              readOnly={archived}
              onCategoryChange={changeCategory}
              onOpen={openFile}
              onDownload={downloadFile}
            />
          ) : (
            <p className="text-slate-700">No documents yet.</p>
          )}
        </>
      )}
    </>
  )
}

function Fact({ label, value }) {
  return (
    <div>
      <dt className="text-slate-600">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  )
}
