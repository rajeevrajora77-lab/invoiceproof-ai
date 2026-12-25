/** A temporary address for a file that was fetched with the user's token. */
export function temporaryUrl(blob) {
  const url = URL.createObjectURL(blob)
  // Give the browser time to read the file before its memory is released.
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
  return url
}

export function saveFile(blob, filename) {
  const link = document.createElement('a')
  link.href = temporaryUrl(blob)
  link.download = filename
  link.click()
}
