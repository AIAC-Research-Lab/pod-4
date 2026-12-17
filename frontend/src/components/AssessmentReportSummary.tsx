import type {
  AssessmentReport,
  ClaimStatusResponse,
} from '../types/api'
import { getAssessmentAgentResults, getAssessmentFindings } from '../utils/assessment'
import { formatDateTime } from '../utils/formatters'

function suppliedTextList(value: unknown): string[] {
  if (typeof value === 'string' && value.trim()) {
    return [value]
  }
  if (!Array.isArray(value)) {
    return []
  }
  return value.filter(
    (item): item is string => typeof item === 'string' && item.trim().length > 0,
  )
}

export function AssessmentReportSummary({
  report,
  status,
}: {
  report?: AssessmentReport
  status?: ClaimStatusResponse
}) {
  const agentResults = Object.values(getAssessmentAgentResults(report, status))
  const missingDocuments = [
    ...new Set(
      agentResults.flatMap((result) =>
        suppliedTextList(result.data.missing_documents),
      ),
    ),
  ]
  const missingInformation = [
    ...new Set([
      ...(report?.unresolved_items ?? []),
      ...agentResults.flatMap((result) => [
        ...suppliedTextList(result.data.missing_information),
        ...suppliedTextList(result.data.unresolved_items),
      ]),
    ]),
  ]
  const limitations = [
    ...new Set(
      agentResults.flatMap((result) => [
        ...suppliedTextList(result.data.limitations),
        ...suppliedTextList(result.data.assessment_limitations),
      ]),
    ),
  ]
  const uncertaintyNotes = [
    ...new Set(
      getAssessmentFindings(report, status)
        .map((finding) => finding.uncertainty_note)
        .filter((note): note is string => Boolean(note)),
    ),
  ]

  return (
    <section
      aria-labelledby="assessment-report-title"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2
            id="assessment-report-title"
            className="text-base font-semibold text-slate-900"
          >
            Consolidated Assessment Report
          </h2>
          <p className="mt-1 text-xs text-slate-600">
            Advisory assessment data for human examiner review.
          </p>
        </div>
        {report?.generated_at && (
          <span className="text-xs text-slate-500">
            Generated {formatDateTime(report.generated_at)}
          </span>
        )}
      </div>

      {report ? (
        <p className="mt-4 rounded-lg border border-sky-100 bg-sky-50/70 p-4 text-sm leading-6 text-slate-800">
          {report.executive_summary}
        </p>
      ) : (
        <p className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
          No consolidated assessment report is available. The claim overview
          and any supplied agent status remain available for review.
        </p>
      )}

      {report && (
        <p className="mt-3 text-xs text-slate-600">
          Financial calculation status:{' '}
          <strong className="font-semibold text-slate-800">
            {report.financial_calculation_status.replaceAll('_', ' ')}
          </strong>
        </p>
      )}

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-slate-200 p-4">
          <h3 className="text-sm font-semibold text-slate-900">
            Missing documents
          </h3>
          {missingDocuments.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
              {missingDocuments.map((item, index) => (
                <li key={`${item}-${index}`}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-slate-500">
              No missing-document details were supplied.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 p-4">
          <h3 className="text-sm font-semibold text-slate-900">
            Missing information and unresolved items
          </h3>
          {missingInformation.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
              {missingInformation.map((item, index) => (
                <li key={`${item}-${index}`}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-slate-500">
              No missing-information or unresolved-item details were supplied.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 p-4 md:col-span-2">
          <h3 className="text-sm font-semibold text-slate-900">
            Assessment limitations and uncertainty
          </h3>
          {limitations.length > 0 || uncertaintyNotes.length > 0 ? (
            <div className="mt-2 space-y-3">
              {limitations.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Supplied limitations
                  </h4>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-slate-700">
                    {limitations.map((item, index) => (
                      <li key={`${item}-${index}`}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
              {uncertaintyNotes.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Finding uncertainty notes
                  </h4>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-slate-700">
                    {uncertaintyNotes.map((item, index) => (
                      <li key={`${item}-${index}`}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <p className="mt-2 text-sm text-slate-500">
              No limitation or uncertainty details were supplied.
            </p>
          )}
        </div>
      </div>
    </section>
  )
}
