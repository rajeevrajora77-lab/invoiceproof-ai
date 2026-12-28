import { formatMoney } from '../../format'

/** The compared values side by side, each with a link to its page in the original. */
export default function ComparedValues({ values, currency, documents, onShowPage }) {
  if (values.length === 0) return null
  return (
    <dl className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
      {values.map((item, index) => {
        const document = documents.find((other) => other.id === item.document_id)
        return (
          <div key={index} className="min-w-0">
            <dt className="text-slate-600">{item.label}</dt>
            <dd className="font-medium break-words">
              {item.value === null ? (
                <span className="font-normal text-slate-600 italic">Not found</span>
              ) : item.kind === 'money' ? (
                formatMoney(item.value, currency)
              ) : (
                item.value
              )}
              {/* A document without extracted fields has no viewer to open. */}
              {item.page_number && document?.processed_at && (
                <button
                  className="ml-2 font-normal text-teal-800 underline"
                  aria-label={`Show page ${item.page_number} of ${document.original_filename}`}
                  onClick={() => onShowPage(document.id, item.page_number)}
                >
                  page {item.page_number}
                </button>
              )}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}
