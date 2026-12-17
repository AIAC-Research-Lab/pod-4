import type { ClaimStatus, DocumentType } from '../types/api'

/**
 * Format a backend decimal string (e.g. "42500.00") with currency code without
 * converting monetary totals into IEEE-754 floating-point numbers.
 */
export function formatMonetaryString(
  amount: string | null | undefined,
  currency: string = 'INR',
): string {
  if (amount === null || amount === undefined || amount.trim() === '') {
    return 'Not calculated'
  }

  const trimmed = amount.trim()
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(trimmed)
  if (!match) {
    return `${currency.toUpperCase()} ${trimmed}`
  }

  const [, sign, wholePart, fracPart = '00'] = match
  const groupedWhole = wholePart.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  const normalizedFrac = fracPart.padEnd(2, '0').slice(0, 2)
  return `${sign}${currency.toUpperCase()} ${groupedWhole}.${normalizedFrac}`
}

export function formatDate(dateStr: string | null | undefined): string {
  if (!dateStr) {
    return '—'
  }
  const parsed = new Date(`${dateStr}T00:00:00Z`)
  if (Number.isNaN(parsed.getTime())) {
    return dateStr
  }
  return new Intl.DateTimeFormat('en-IN', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    timeZone: 'UTC',
  }).format(parsed)
}

export function formatDateTime(isoString: string | null | undefined): string {
  if (!isoString) {
    return '—'
  }
  const parsed = new Date(isoString)
  if (Number.isNaN(parsed.getTime())) {
    return isoString
  }
  return new Intl.DateTimeFormat('en-IN', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(parsed)
}

export const CLAIM_STATUS_LABELS: Record<ClaimStatus, string> = {
  submitted: 'Submitted',
  processing: 'Processing',
  pending_human_review: 'Pending Human Review',
  human_reviewed: 'Human Reviewed',
  failed: 'Failed',
}

export const DOCUMENT_TYPE_LABELS: Record<DocumentType, string> = {
  hospital_bill: 'Hospital Bill',
  discharge_summary: 'Discharge Summary',
  prescription: 'Prescription',
  policy_document: 'Policy Document',
  diagnostic_report: 'Diagnostic Report',
  other: 'Other',
}
