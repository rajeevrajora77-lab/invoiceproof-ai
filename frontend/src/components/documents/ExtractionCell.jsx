import { EXTRACTABLE_CATEGORIES } from '../../format'
import StatusBadge from '../common/StatusBadge'
import { SECONDARY_BUTTON } from '../common/styles'

const EXTRACTABLE = ['application/pdf', 'image/jpeg', 'image/png']
const FINISHED = ['completed', 'needs_review']

/** Extraction status of one document, with the actions that fit it. */
export default function ExtractionCell({ item, readOnly, viewing, onExtract, onView }) {
  const status = item.processing_status
  const canExtract =
    !readOnly &&
    status !== 'processing' &&
    item.category in EXTRACTABLE_CATEGORIES &&
    EXTRACTABLE.includes(item.mime_type)
  // A failed second attempt leaves the fields of the first one in place.
  const hasFields = Boolean(item.processed_at)
  if (!canExtract && !hasFields && status === 'uploaded') return '–'

  let label = 'Try again'
  if (status === 'uploaded') label = 'Extract fields'
  if (FINISHED.includes(status)) label = 'Extract again'
  return (
    <div className="min-w-44 space-y-2">
      <StatusBadge status={status} />
      {item.processing_error && <p className="text-xs text-red-800">{item.processing_error}</p>}
      <div className="flex flex-wrap gap-2">
        {canExtract && (
          <button className={SECONDARY_BUTTON} onClick={() => onExtract(item)}>
            {label}
          </button>
        )}
        {hasFields && (
          <button
            className={SECONDARY_BUTTON}
            aria-expanded={viewing}
            onClick={() => onView(viewing ? null : item.id)}
          >
            {viewing ? 'Hide fields' : 'View fields'}
          </button>
        )}
      </div>
    </div>
  )
}
