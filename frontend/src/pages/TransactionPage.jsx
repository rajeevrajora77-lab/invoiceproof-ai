import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'

import ErrorBanner from '../components/common/ErrorBanner'
import StatusBadge from '../components/common/StatusBadge'
import DocumentTable from '../components/documents/DocumentTable'
import DocumentViewer from '../components/documents/DocumentViewer'
import ExtractedFields from '../components/documents/ExtractedFields'
import UploadForm from '../components/documents/UploadForm'
import ExportButton from '../components/export/ExportButton'
import CopilotSection from '../components/copilot/CopilotSection'
import ChecksSection from '../components/matching/ChecksSection'
import TimelineSection from '../components/timeline/TimelineSection'
import { useAuth } from '../context/AuthContext'
import { saveFile, temporaryUrl } from '../download'
import { formatMoney, TRANSACTION_TYPES } from '../format'

const POLL_MILLISECONDS = 2000

export default function TransactionPage() {
  const { transactionId } = useParams()
  const { request } = useAuth()
  const [transaction, setTransaction] = useState(null)
  const [documents, setDocuments] = useState([])
  const [viewedId, setViewedId] = useState(null)
  const [page, setPage] = useState(null)
  const [refreshCount, setRefreshCount] = useState(0)
  const [error, setError] = useState(null)
  const viewer = useRef(null)

  const load = useCallback(
    async (signal) => {
      try {
        const [detail, files] = await Promise.all([
          request(`/transactions/${transactionId}`, { signal }),
          request(`/transactions/${transactionId}/documents`, { signal }),
        ])
        setTransaction(detail)
        setDocuments(files)
        setRefreshCount((count) => count + 1)
        setError(null)
      } catch (failure) {
        if (signal?.aborted) return
        setError(failure)
        // A new list makes the effect below ask again, so a short outage does not end the wait.
        setDocuments((current) => [...current])
      }
    },
    [request, transactionId],
  )

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  // Each reload replaces the documents, so this runs again until nothing is processing.
  useEffect(() => {
    if (!documents.some((item) => item.processing_status === 'processing')) return undefined
    const controller = new AbortController()
    const timer = setTimeout(() => load(controller.signal), POLL_MILLISECONDS)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [documents, load])

  async function extractFields({ id, processing_status: status }) {
    const finished = status === 'completed' || status === 'needs_review'
    try {
      await request(`/documents/${id}/extract`, {
        method: 'POST',
        body: { force_reextract: finished },
      })
      await load()
    } catch (failure) {
      // The attempt may have started or ended anyway, so show the current status too.
      await load()
      setError(failure)
    }
  }

  async function changeCategory({ id }, category) {
    try {
      await request(`/documents/${id}/classification`, { method: 'PATCH', body: { category } })
      // The status of the transaction can change with it.
      await load()
    } catch (failure) {
      setError(failure)
    }
  }

  function fetchFile({ id }, disposition) {
    return request(`/documents/${id}/download?disposition=${disposition}`, { asBlob: true })
  }

  async function openFile(item) {
    // The tab is opened during the click. Browsers block one that is opened later.
    const tab = window.open('', '_blank')
    try {
      const url = temporaryUrl(await fetchFile(item, 'inline'))
      if (tab) tab.location.href = url
    } catch (failure) {
      tab?.close()
      setError(failure)
    }
  }

  async function downloadFile(item) {
    try {
      saveFile(await fetchFile(item, 'attachment'), item.original_filename)
    } catch (failure) {
      setError(failure)
    }
  }

  function view(id) {
    setViewedId(id)
    setPage(null)
  }

  function showPage(id, number) {
    setViewedId(id)
    setPage(number)
    viewer.current?.scrollIntoView?.({ behavior: 'smooth' })
  }

  const viewed = documents.find((item) => item.id === viewedId)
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
          <ExportButton
            transaction={transaction}
            disabled={documents.some((item) => item.processing_status === 'processing')}
          />
          <h2 className="mb-3 text-lg font-semibold">Documents</h2>
          {!archived && <UploadForm transactionId={transactionId} onUploaded={() => load()} />}
          {documents.length > 0 ? (
            <DocumentTable
              documents={documents}
              readOnly={archived}
              viewedId={viewedId}
              onCategoryChange={changeCategory}
              onOpen={openFile}
              onDownload={downloadFile}
              onExtract={extractFields}
              onView={view}
            />
          ) : (
            <p className="text-slate-700">No documents yet.</p>
          )}
          <div ref={viewer} />
          {viewed && (
            <div className="mt-6 grid gap-6 lg:grid-cols-2">
              <DocumentViewer key={viewed.id} document={viewed} page={page} />
              <ExtractedFields
                // A new extraction or another document starts with fresh data.
                key={`${viewed.id} ${viewed.processed_at}`}
                document={viewed}
                currency={transaction.currency}
                readOnly={archived || viewed.processing_status === 'processing'}
                onShowPage={setPage}
                // The checks below and the status of the transaction can be out of date now.
                onReviewed={() => load()}
              />
            </div>
          )}
          <ChecksSection
            transaction={transaction}
            documents={documents}
            readOnly={archived}
            onChanged={() => load()}
            onShowPage={showPage}
          />
          <TimelineSection
            transactionId={transactionId}
            currency={transaction.currency}
            refreshKey={refreshCount}
            onShowPage={showPage}
          />
          <CopilotSection transactionId={transactionId} />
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
