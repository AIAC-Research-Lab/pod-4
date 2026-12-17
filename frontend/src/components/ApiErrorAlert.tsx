import { AlertTriangle } from 'lucide-react'
import { ApiClientError } from '../api'

interface ValidationIssue {
  loc?: Array<string | number>
  msg?: string
}

function extractValidationMessages(details: unknown): string[] {
  if (!Array.isArray(details)) {
    return []
  }
  return details
    .filter(
      (item): item is ValidationIssue =>
        typeof item === 'object' && item !== null,
    )
    .map((issue) => {
      const path = Array.isArray(issue.loc)
        ? issue.loc.filter((part) => part !== 'body').join('.')
        : ''
      const msg = issue.msg ?? 'Invalid value'
      return path ? `${path}: ${msg}` : msg
    })
}

export function ApiErrorAlert({
  error,
  title = 'Request Error',
}: {
  error: unknown
  title?: string
}) {
  if (!error) {
    return null
  }

  const isApiError = error instanceof ApiClientError
  const message =
    error instanceof Error ? error.message : 'An unexpected error occurred.'
  const validationMessages = isApiError
    ? extractValidationMessages(error.details)
    : []

  return (
    <div
      className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"
      role="alert"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2 font-semibold">
            <span>{title}</span>
            {isApiError && (
              <code className="rounded bg-rose-100 px-1.5 py-0.5 text-xs font-medium text-rose-900">
                {error.errorCode}
                {error.status > 0 ? ` · HTTP ${error.status}` : ''}
              </code>
            )}
          </div>
          <p className="text-rose-800">{message}</p>
          {validationMessages.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-rose-800">
              {validationMessages.map((item, idx) => (
                <li key={`${item}-${idx}`}>{item}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}
