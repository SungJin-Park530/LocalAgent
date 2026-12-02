export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : JSON.stringify(detail) ?? `HTTP ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export async function assertOk(response: Response): Promise<void> {
  if (!response.ok) {
    let detail: unknown = response.statusText || `HTTP ${response.status}`
    try {
      const payload: unknown = await response.json()
      if (payload !== null && typeof payload === 'object' && 'detail' in payload) {
        detail = payload.detail
      }
    } catch {}
    throw new ApiError(response.status, detail)
  }
}

export async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    ...(body === undefined ? {} : {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  })

  await assertOk(response)
  return response.json() as Promise<T>
}