import { DOCUMENT_CATEGORIES, formatDate, formatFileSize } from '../../format'
import { Options } from '../common/Field'
import { INPUT, SECONDARY_BUTTON } from '../common/styles'

// Types a browser can show on its own.
const VIEWABLE = ['application/pdf', 'image/jpeg', 'image/png']

export default function DocumentTable({ documents, readOnly, onCategoryChange, onOpen, onDownload }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-slate-600">
          <tr className="*:px-4 *:py-3 *:font-medium">
            <th>File</th>
            <th>Category</th>
            <th>Uploaded</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {documents.map((item) => (
            <tr key={item.id} className="*:px-4 *:py-3">
              <td>
                <p className="min-w-40 font-medium break-words">{item.original_filename}</p>
                <p className="text-xs text-slate-600">
                  {formatFileSize(item.file_size_bytes)}
                  {item.page_count && `, ${item.page_count} page${item.page_count > 1 ? 's' : ''}`}
                </p>
                {item.duplicate_detected && (
                  <p className="text-xs font-medium text-amber-800">
                    Possible duplicate: the same file was uploaded more than once
                  </p>
                )}
              </td>
              <td>
                <select
                  aria-label={`Category of ${item.original_filename}`}
                  className={INPUT}
                  value={item.category}
                  disabled={readOnly}
                  onChange={(event) => onCategoryChange(item, event.target.value)}
                >
                  <Options options={DOCUMENT_CATEGORIES} />
                </select>
              </td>
              <td className="whitespace-nowrap">{formatDate(item.uploaded_at)}</td>
              <td className="space-x-2 whitespace-nowrap">
                {VIEWABLE.includes(item.mime_type) && (
                  <button className={SECONDARY_BUTTON} onClick={() => onOpen(item)}>
                    Open
                  </button>
                )}
                <button className={SECONDARY_BUTTON} onClick={() => onDownload(item)}>
                  Download
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
