import type { ClaimStatus, DocumentType } from '../types/api'
import { CLAIM_STATUS_LABELS, DOCUMENT_TYPE_LABELS } from '../utils/formatters'

const CLAIM_STATUS_STYLES: Record<ClaimStatus, string> = {
  submitted: 'border-slate-200 bg-slate-100 text-slate-800',
  processing: 'border-sky-200 bg-sky-50 text-sky-900',
  pending_human_review: 'border-amber-200 bg-amber-50 text-amber-900',
  human_reviewed: 'border-emerald-200 bg-emerald-50 text-emerald-900',
  failed: 'border-rose-200 bg-rose-50 text-rose-900',
}

export function ClaimStatusBadge({ status }: { status: ClaimStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${CLAIM_STATUS_STYLES[status]}`}
    >
      {CLAIM_STATUS_LABELS[status]}
    </span>
  )
}

export function DocumentTypeBadge({ type }: { type: DocumentType }) {
  return (
    <span className="inline-flex items-center rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-700">
      {DOCUMENT_TYPE_LABELS[type]}
    </span>
  )
}
