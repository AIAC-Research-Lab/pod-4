import { ExternalLink, FileText, Info } from 'lucide-react'
import type {
  AssessmentReport,
  ClaimStatusResponse,
  DocumentRecord,
  Finding,
} from '../types/api'
import { getAssessmentFindings } from '../utils/assessment'

interface EvidenceItem {
  finding: Finding
  documentName: string
  pageNumber: number | null
  section: string | null
  quote: string
  document?: DocumentRecord
}

export function EvidenceViewer({
  documents,
  report,
  status,
  sessionPreviewUrls,
}: {
  documents: DocumentRecord[]
  report?: AssessmentReport
  status?: ClaimStatusResponse
  sessionPreviewUrls: Record<string, string>
}) {
  const evidenceItems: EvidenceItem[] = getAssessmentFindings(
    report,
    status,
  ).flatMap((finding) => {
    const references = finding.supporting_evidence.length
      ? finding.supporting_evidence
      : finding.source_document || finding.page_reference !== null
        ? [
            {
              document_id: finding.source_document_id,
              document_name: finding.source_document,
              page_number: finding.page_reference,
              section: null,
              quote: '',
            },
          ]
        : []

    return references.map((evidence) => {
        const document =
          documents.find(
            (item) => evidence.document_id && item.document_id === evidence.document_id,
          ) ??
          documents.find(
            (item) =>
              evidence.document_name &&
              item.file_name === evidence.document_name,
          )
        return {
          finding,
          documentName:
            evidence.document_name ||
            finding.source_document ||
            document?.file_name ||
            '',
          pageNumber: evidence.page_number,
          section: evidence.section,
          quote: evidence.quote,
          document,
        }
      })
  })

  return (
    <section
      aria-labelledby="evidence-viewer-title"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div>
        <h2
          id="evidence-viewer-title"
          className="text-base font-semibold text-slate-900"
        >
          Evidence Viewer
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          References and previews are shown only when supplied or available in
          this session.
        </p>
      </div>

      {evidenceItems.length === 0 ? (
        <p className="mt-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
          No evidence references were supplied.
        </p>
      ) : (
        <ul className="mt-4 space-y-3">
          {evidenceItems.map((item, index) => {
            const previewUrl = item.document
              ? sessionPreviewUrls[item.document.document_id]
              : undefined
            return (
              <li
                key={`${item.finding.finding_id}-${index}`}
                className="rounded-lg border border-slate-200 p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Finding: {item.finding.category}
                    </p>
                    <div className="mt-1 flex items-center gap-2 text-sm font-medium text-slate-900">
                      <FileText className="h-4 w-4 shrink-0 text-sky-800" />
                      <span className="break-all">
                        {item.documentName || 'Document name not supplied'}
                      </span>
                    </div>
                  </div>
                  {previewUrl ? (
                    <a
                      href={previewUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex shrink-0 items-center gap-1 rounded-md border border-sky-200 bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-900 hover:bg-sky-100"
                    >
                      Open session preview
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : (
                    <span
                      className="inline-flex shrink-0 items-center gap-1 text-xs text-slate-500"
                      title={
                        item.quote
                          ? 'File preview is only available for documents uploaded in this browser session; the supplied text excerpt is shown below.'
                          : 'File preview is only available for documents uploaded in this browser session.'
                      }
                    >
                      <Info className="h-3.5 w-3.5" />
                      <span>Preview unavailable</span>
                      {item.quote && (
                        <span className="text-[11px] text-slate-400">
                          (excerpt below)
                        </span>
                      )}
                    </span>
                  )}
                </div>

                <dl className="mt-3 grid gap-x-4 gap-y-1 text-xs text-slate-600 sm:grid-cols-2">
                  <div>
                    <dt className="inline font-semibold">Page: </dt>
                    <dd className="inline">
                      {item.pageNumber ?? 'Not supplied'}
                    </dd>
                  </div>
                  {item.section && (
                    <div>
                      <dt className="inline font-semibold">Section: </dt>
                      <dd className="inline">{item.section}</dd>
                    </div>
                  )}
                  {item.quote && (
                    <div className="sm:col-span-2">
                      <dt className="font-semibold">Supplied excerpt</dt>
                      <dd className="mt-1 whitespace-pre-wrap rounded bg-slate-50 p-2 text-slate-700">
                        {item.quote}
                      </dd>
                    </div>
                  )}
                </dl>
              </li>
            )
          })}
        </ul>
      )}

      {documents.length === 0 && (
        <p className="mt-3 text-xs text-slate-500">
          No uploaded document metadata is available for preview matching.
        </p>
      )}
    </section>
  )
}
