export default function ErrorBanner({ error }) {
  if (!error) return null
  return (
    <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800">
      <p>{error.message}</p>
      {error.fields?.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {error.fields.map((message, index) => (
            <li key={`${index}-${message}`}>{message}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
