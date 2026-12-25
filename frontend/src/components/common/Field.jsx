import { INPUT, SELECT } from './styles'

/** A labelled input, or a select when options ({ value: label }) are given. */
export default function Field({ label, hint, options, ...input }) {
  const props = {
    id: input.name,
    'aria-describedby': hint && `${input.name}-hint`,
    className: `mt-1 w-full ${options ? SELECT : INPUT}`,
    ...input,
  }
  return (
    <div>
      <label htmlFor={input.name} className="text-sm font-medium">
        {label}
      </label>
      {options ? (
        <select {...props}>
          <Options options={options} />
        </select>
      ) : (
        <input {...props} />
      )}
      {hint && (
        <p id={`${input.name}-hint`} className="mt-1 text-xs text-slate-600">
          {hint}
        </p>
      )}
    </div>
  )
}

export function Options({ options }) {
  return Object.entries(options).map(([value, text]) => (
    <option key={value} value={value}>
      {text}
    </option>
  ))
}
