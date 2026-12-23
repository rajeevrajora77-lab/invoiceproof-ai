const STATUSES = {
  draft: ['Draft', 'bg-slate-100 text-slate-700'],
  in_review: ['In review', 'bg-blue-100 text-blue-800'],
  discrepancies_open: ['Discrepancies open', 'bg-amber-100 text-amber-900'],
  ready_for_export: ['Ready for export', 'bg-green-100 text-green-800'],
  archived: ['Archived', 'bg-slate-200 text-slate-600'],
}

export default function StatusBadge({ status }) {
  const [label, colours] = STATUSES[status] ?? [status, STATUSES.draft[1]]
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium whitespace-nowrap ${colours}`}>
      {label}
    </span>
  )
}
