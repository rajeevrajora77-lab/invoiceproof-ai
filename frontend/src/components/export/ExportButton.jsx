import { useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import { saveFile } from '../../download'
import ErrorBanner from '../common/ErrorBanner'
import { PRIMARY_BUTTON } from '../common/styles'

/** Creates a new Evidence Pack and downloads it. The server allows it in every status. */
export default function ExportButton({ transaction, disabled }) {
  const { request } = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [filename, setFilename] = useState(null)

  async function exportPack() {
    const path = `/transactions/${transaction.id}/evidence-pack`
    setBusy(true)
    setError(null)
    setFilename(null)
    try {
      const pack = await request(path, { method: 'POST' })
      saveFile(await request(`${path}/download`, { asBlob: true }), pack.filename)
      setFilename(pack.filename)
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  const warning = warningFor(transaction)
  return (
    <section aria-label="Evidence Pack" className="mb-6">
      <div className="flex flex-wrap items-center gap-4">
        <button className={PRIMARY_BUTTON} disabled={busy || disabled} onClick={exportPack}>
          {busy ? 'Creating PDF…' : 'Export Evidence Pack (PDF)'}
        </button>
        {warning && <p className="text-sm text-amber-900">{warning}</p>}
        {filename && (
          <p role="status" className="text-sm text-slate-700">
            {filename} was downloaded.
          </p>
        )}
      </div>
      <div className="mt-2">
        <ErrorBanner error={error} />
      </div>
    </section>
  )
}

function warningFor({ status, open_discrepancies: open }) {
  if (open > 0) return `Open problems: ${open}. The PDF will list them.`
  if (status === 'draft' || status === 'in_review') {
    return 'The review is not finished. Run the checks first, or the PDF will say so.'
  }
  return null
}
