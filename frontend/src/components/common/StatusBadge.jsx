const STATUSES = {
  draft: ['Draft', 'bg-slate-100 text-slate-700'],
  in_review: ['In review', 'bg-blue-100 text-blue-800'],
  discrepancies_open: ['Discrepancies open', 'bg-amber-100 text-amber-900'],
  ready_for_export: ['Ready for export', 'bg-green-100 text-green-800'],
  archived: ['Archived', 'bg-slate-200 text-slate-600'],
  // Documents
  uploaded: ['Not extracted', 'bg-slate-100 text-slate-700'],
  processing: ['Extracting…', 'bg-blue-100 text-blue-800'],
  completed: ['Extracted', 'bg-green-100 text-green-800'],
  extraction_deferred: ['AI unavailable', 'bg-amber-100 text-amber-900'],
  ocr_failed: ['Text not readable', 'bg-red-100 text-red-800'],
  failed: ['Extraction failed', 'bg-red-100 text-red-800'],
  // Extracted fields. A document can need review too.
  needs_review: ['Needs review', 'bg-amber-100 text-amber-900'],
  unverified: ['Not reviewed', 'bg-slate-100 text-slate-700'],
  confirmed: ['Confirmed', 'bg-green-100 text-green-800'],
  corrected: ['Corrected', 'bg-green-100 text-green-800'],
}

export default function StatusBadge({ status }) {
  const [label, colours] = STATUSES[status] ?? [status, STATUSES.draft[1]]
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium whitespace-nowrap ${colours}`}>
      {label}
    </span>
  )
}
