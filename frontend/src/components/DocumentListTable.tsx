import { ExternalLink, FileText, Info, Trash2 } from 'lucide-react'
import type { DocumentRecord } from '../types/api'
import { formatDateTime } from '../utils/formatters'
import { DocumentTypeBadge } from './StatusBadge'

export function DocumentListTable({
  documents,
  isLoading,
  sessionPreviewUrls,
  sessionFileSizes = {},
  assessmentGeneratedAt,
  assessmentHasRun = false,
  canRemoveDocuments = false,
  removeUnavailableReason,
  removeNotice,
  isRemovingDocument = false,
  onRemoveDocument,
}: {
  documents: DocumentRecord[]
  isLoading: boolean
  sessionPreviewUrls: Record<string, string>
  sessionFileSizes?: Record<string, number>
  assessmentGeneratedAt?: string
  assessmentHasRun?: boolean
  canRemoveDocuments?: boolean
  removeUnavailableReason?: string
  removeNotice?: string
  isRemovingDocument?: boolean
  onRemoveDocument?: (documentId: string) => void
}) {
  function formatFileSize(bytes: number | undefined): string {
    if (bytes === undefined) {
      return 'Not provided'
    }
    if (bytes < 1024) {
      return `${bytes} B`
    }
    if (bytes < 1024 * 1024) {
      return `${(bytes / 1024).toFixed(1)} KB`
    }
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
  }

  function receivedAfterAssessment(document: DocumentRecord): boolean {
    if (!assessmentGeneratedAt) {
      return false
    }
    const uploadedAt = Date.parse(document.created_at)
    const assessedAt = Date.parse(assessmentGeneratedAt)
    return (
      !Number.isNaN(uploadedAt) &&
      !Number.isNaN(assessedAt) &&
      uploadedAt > assessedAt
    )
  }

  const hasEvidenceAfterAssessment = documents.some(receivedAfterAssessment)

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Registered Documents ({documents.length})
          </h2>
          <p className="text-xs text-slate-500">
            Adding evidence does not automatically start or restart an assessment.
          </p>
        </div>
      </div>

      {isLoading ? (
        <div className="p-6 text-sm text-slate-500">Loading documents...</div>
      ) : documents.length === 0 ? (
        <div className="p-8 text-center">
          <FileText className="mx-auto h-8 w-8 text-slate-300" />
          <p className="mt-2 text-sm font-medium text-slate-700">
            No documents uploaded yet
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Upload a synthetic hospital bill, discharge summary, prescription,
            or policy document above.
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">File Name</th>
                <th className="px-5 py-3">Category</th>
                <th className="px-5 py-3">Upload Status</th>
                <th className="px-5 py-3">File Size</th>
                <th className="px-5 py-3">MIME / Storage</th>
                <th className="px-5 py-3">Pages / OCR</th>
                <th className="px-5 py-3">Uploaded</th>
                <th className="px-5 py-3 text-right">Preview</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {documents.map((doc) => {
                const previewUrl = sessionPreviewUrls[doc.document_id]
                const newEvidence = receivedAfterAssessment(doc)
                return (
                  <tr key={doc.document_id} className="hover:bg-slate-50/70">
                    <td className="px-5 py-3.5 font-medium text-slate-900">
                      <div className="flex items-center gap-2">
                        <FileText className="h-4 w-4 shrink-0 text-sky-800" />
                        <span className="truncate max-w-xs" title={doc.file_name}>
                          {doc.file_name}
                        </span>
                      </div>
                      {newEvidence && (
                        <div className="mt-1 inline-flex rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                          Received after assessment
                        </div>
                      )}
                      <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                        {doc.storage_path}
                      </div>
                    </td>
                    <td className="px-5 py-3.5">
                      <DocumentTypeBadge type={doc.document_type} />
                    </td>
                    <td className="px-5 py-3.5">
                      <span className="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
                        Uploaded
                      </span>
                    </td>
                    <td className="px-5 py-3.5 text-xs tabular-nums text-slate-600">
                      {formatFileSize(sessionFileSizes[doc.document_id])}
                    </td>
                    <td className="px-5 py-3.5 text-xs text-slate-600">
                      <div>{doc.mime_type}</div>
                      <div className="text-slate-400">{doc.storage_bucket}</div>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-slate-600 tabular-nums">
                      <div>
                        Pages: {doc.page_count !== null ? doc.page_count : 'Pending'}
                      </div>
                      <div className="text-slate-400">
                        OCR: {doc.ocr_applied ? 'Applied' : 'Not yet'}
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-slate-600 tabular-nums">
                      {formatDateTime(doc.created_at)}
                    </td>
                    <td className="px-5 py-3.5 text-right text-xs">
                      {previewUrl ? (
                        <a
                          href={previewUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded-md border border-sky-200 bg-sky-50 px-2.5 py-1 font-medium text-sky-900 hover:bg-sky-100"
                        >
                          Open
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : (
                        <span
                          className="inline-flex items-center gap-1 text-slate-400"
                          title="Backend currently exposes document metadata only; upload in this session to preview locally."
                        >
                          <Info className="h-3.5 w-3.5" />
                          Metadata only
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      {canRemoveDocuments && onRemoveDocument ? (
                        <button
                          type="button"
                          disabled={isRemovingDocument}
                          onClick={() => onRemoveDocument(doc.document_id)}
                          aria-label={`Remove uploaded ${doc.file_name}`}
                          className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-800 hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          Remove
                        </button>
                      ) : (
                        <span
                          className="inline-flex items-center gap-1 text-xs text-slate-400"
                          title={removeUnavailableReason}
                        >
                          <Info className="h-3.5 w-3.5" />
                          Not permitted
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {hasEvidenceAfterAssessment && (
        <p
          role="note"
          className="border-t border-amber-200 bg-amber-50 px-5 py-3 text-xs text-amber-950"
        >
          Additional evidence was received after the latest supplied assessment.
          No reassessment was triggered; the existing assessment may not include
          these documents.
        </p>
      )}

      {documents.length > 0 &&
        assessmentHasRun &&
        !assessmentGeneratedAt && (
          <p
            role="note"
            className="border-t border-slate-200 bg-slate-50 px-5 py-3 text-xs text-slate-600"
          >
            An assessment result is available, but no assessment timestamp was
            supplied. It cannot be determined whether these documents arrived
            afterward.
          </p>
        )}

      {documents.length > 0 && !canRemoveDocuments && removeUnavailableReason && (
        <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
          {removeUnavailableReason}
        </p>
      )}

      {documents.length > 0 && canRemoveDocuments && removeNotice && (
        <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
          {removeNotice}
        </p>
      )}
    </section>
  )
}
