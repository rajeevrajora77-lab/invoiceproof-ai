import { useState } from 'react'

import { useAuth } from '../../context/AuthContext'
import { DOCUMENT_CATEGORIES } from '../../format'
import ErrorBanner from '../common/ErrorBanner'
import Field from '../common/Field'
import { PRIMARY_BUTTON } from '../common/styles'

// The backend's default limit. Checking here saves sending a file that will be refused.
const MAX_MEGABYTES = 10

export default function UploadForm({ transactionId, onUploaded }) {
  const { request } = useAuth()
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function uploadOne(file, category) {
    if (file.size > MAX_MEGABYTES * 1024 * 1024) {
      throw new Error(`The file is larger than ${MAX_MEGABYTES} MB.`)
    }
    const body = new FormData()
    body.append('category', category)
    body.append('file', file)
    await request(`/transactions/${transactionId}/documents`, { method: 'POST', body })
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const form = event.currentTarget
    const category = form.elements.category.value
    const failures = []
    setError(null)
    setBusy(true)
    for (const file of form.elements.files.files) {
      try {
        await uploadOne(file, category)
      } catch (failure) {
        failures.push(`${file.name}: ${failure.message}`)
      }
    }
    form.reset()
    setBusy(false)
    if (failures.length > 0) {
      setError({ message: 'Some files were not uploaded.', fields: failures })
    }
    onUploaded()
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="mb-4 space-y-4 rounded-lg border border-slate-200 bg-white p-4"
    >
      <ErrorBanner error={error} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="Files"
          name="files"
          type="file"
          multiple
          required
          accept=".pdf,.jpg,.jpeg,.png,.xlsx,.csv"
          hint={`PDF, JPG, PNG, XLSX or CSV, up to ${MAX_MEGABYTES} MB each.`}
        />
        <Field
          label="Category"
          name="category"
          options={DOCUMENT_CATEGORIES}
          hint="You can change it for each file after upload."
        />
      </div>
      <button disabled={busy} className={PRIMARY_BUTTON}>
        {busy ? 'Uploading…' : 'Upload'}
      </button>
    </form>
  )
}
