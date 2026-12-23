const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1'

export class ApiError extends Error {
  constructor(status, error = {}) {
    super(error.message || 'Something went wrong. Try again.')
    this.status = status
    this.code = error.code
    // Pydantic prefixes its own messages with "Value error, ".
    this.fields = (error.details?.fields || []).map(({ message }) =>
      message.replace(/^Value error, /, ''),
    )
  }
}

export async function apiRequest(path, { method = 'GET', body, token, signal, asBlob = false } = {}) {
  // The browser sets the Content-Type of a form itself, including its boundary.
  const isForm = body instanceof FormData
  const headers = {}
  if (body && !isForm) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: body && !isForm ? JSON.stringify(body) : body,
      signal,
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError(0, { message: 'Cannot reach the server. Check that the backend is running.' })
  }
  if (response.ok && asBlob) return response.blob()
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new ApiError(response.status, data.error)
  return data
}
