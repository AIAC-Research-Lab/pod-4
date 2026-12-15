import type { ApiErrorResponse } from '../types/api'

const RAW_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
export const API_BASE_URL = RAW_BASE_URL.trim().replace(/\/+$/, '')
export const API_V1_PREFIX = '/api/v1'

export function isMockApiEnabled(): boolean {
  const raw = (import.meta.env.VITE_USE_MOCK_API as string | undefined) ?? ''
  return raw.trim().toLowerCase() === 'true'
}

export class ApiClientError extends Error {
  readonly status: number
  readonly errorCode: string
  readonly details: unknown
  readonly timestamp?: string

  constructor(
    message: string,
    options: {
      status: number
      errorCode?: string
      details?: unknown
      timestamp?: string
    },
  ) {
    super(message)
    this.name = 'ApiClientError'
    this.status = options.status
    this.errorCode = options.errorCode ?? 'request_failed'
    this.details = options.details ?? null
    this.timestamp = options.timestamp
  }
}

export function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  return API_BASE_URL ? `${API_BASE_URL}${normalizedPath}` : normalizedPath
}

function isApiErrorResponse(value: unknown): value is ApiErrorResponse {
  return (
    typeof value === 'object' &&
    value !== null &&
    'error_code' in value &&
    'detail' in value &&
    typeof (value as ApiErrorResponse).error_code === 'string' &&
    typeof (value as ApiErrorResponse).detail === 'string'
  )
}

export async function requestJson<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers)
  const isFormData = init.body instanceof FormData

  if (!isFormData && init.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (!headers.has('Accept')) {
    headers.set('Accept', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(buildApiUrl(path), {
      ...init,
      headers,
    })
  } catch (err) {
    const message =
      err instanceof Error ? err.message : 'Network request to backend failed.'
    throw new ApiClientError(message, {
      status: 0,
      errorCode: 'network_error',
    })
  }

  const contentType = response.headers.get('content-type') ?? ''
  const isJson = contentType.includes('application/json')
  const payload: unknown = isJson ? await response.json().catch(() => null) : null

  if (!response.ok) {
    if (isApiErrorResponse(payload)) {
      throw new ApiClientError(payload.detail, {
        status: response.status,
        errorCode: payload.error_code,
        details: payload.details,
        timestamp: payload.timestamp,
      })
    }

    throw new ApiClientError(
      `Backend request failed with HTTP ${response.status}.`,
      {
        status: response.status,
        errorCode: 'http_error',
        details: payload,
      },
    )
  }

  return payload as T
}
