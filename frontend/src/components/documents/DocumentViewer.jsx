import { useEffect, useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import ErrorBanner from '../common/ErrorBanner'

/** The original file beside its fields. Opening it is audited by the server as a view. */
export default function DocumentViewer({ document, page }) {
  const { request } = useAuth()
  const [url, setUrl] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    let created = null
    request(`/documents/${document.id}/download?disposition=inline`, {
      asBlob: true,
      signal: controller.signal,
    })
      .then((blob) => {
        created = URL.createObjectURL(blob)
        setUrl(created)
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure)
      })
    return () => {
      controller.abort()
      if (created) URL.revokeObjectURL(created)
    }
  }, [request, document.id])

  const isPdf = document.mime_type === 'application/pdf'
  const name = document.original_filename
  return (
    <section
      aria-label={`Original of ${name}`}
      className="min-w-0 lg:sticky lg:top-4 lg:self-start"
    >
      <h2 className="mb-3 text-lg font-semibold">Original</h2>
      <ErrorBanner error={error} />
      {!url && !error && <p role="status">Loading the original…</p>}
      {url && isPdf && (
        <iframe
          // A new frame, because most PDF viewers ignore a changed #page in the same one.
          key={page ?? 1}
          title={`${name}, page ${page ?? 1}`}
          src={`${url}#page=${page ?? 1}`}
          className="h-[75vh] w-full rounded-lg border border-slate-200 bg-white"
        />
      )}
      {url && !isPdf && (
        <img src={url} alt={name} className="w-full rounded-lg border border-slate-200" />
      )}
    </section>
  )
}
