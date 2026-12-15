import { AlertTriangle, Info, OctagonAlert } from 'lucide-react'
import type {
  AssessmentReport,
  ClaimStatusResponse,
  Finding,
  FindingSeverity,
} from '../types/api'
import { getAssessmentFindings } from '../utils/assessment'
import { examinerAssessmentMessages } from '../utils/assessmentMessages'

function severityPresentation(severity: FindingSeverity) {
  const presentations: Record<
    FindingSeverity,
    { label: string; className: string; Icon: typeof Info }
  > = {
    info: {
      label: 'Informational',
      className: 'border-sky-200 bg-sky-50 text-sky-900',
      Icon: Info,
    },
    low: {
      label: 'Low severity',
      className: 'border-slate-200 bg-slate-50 text-slate-700',
      Icon: Info,
    },
    medium: {
      label: 'Medium severity',
      className: 'border-amber-200 bg-amber-50 text-amber-900',
      Icon: AlertTriangle,
    },
    high: {
      label: 'High severity',
      className: 'border-rose-200 bg-rose-50 text-rose-900',
      Icon: AlertTriangle,
    },
    critical: {
      label: 'Critical severity',
      className: 'border-rose-300 bg-rose-100 text-rose-950',
      Icon: OctagonAlert,
    },
  }
  return presentations[severity]
}

const AGENT_LABELS: Record<Finding['agent_name'], string> = {
  document_intelligence: 'Document Intelligence',
  medical_verification: 'Medical Record Verification',
  policy_interpretation: 'Policy Interpretation',
  anomaly_detection: 'Fraud and Anomaly Detection',
  expense_assessment: 'Expense Assessment',
}

const SEVERITY_ORDER: FindingSeverity[] = [
  'critical',
  'high',
  'medium',
  'low',
  'info',
]

export function FindingsSummary({
  report,
  status,
}: {
  report?: AssessmentReport
  status?: ClaimStatusResponse
}) {
  const findings = getAssessmentFindings(report, status)
  const groupedFindings = SEVERITY_ORDER.map((severity) => ({
    severity,
    findings: findings.filter((finding) => finding.severity === severity),
  })).filter((group) => group.findings.length > 0)
  const warnings = [
    ...new Set(
      examinerAssessmentMessages([
        ...(status?.warnings ?? []),
        ...(report?.warnings ?? []),
      ]),
    ),
  ]
  const errors = [
    ...new Set(
      examinerAssessmentMessages([
        ...(status?.errors ?? []),
        ...(report?.errors ?? []),
      ]),
    ),
  ]
  const unresolvedItems = report?.unresolved_items ?? []

  return (
    <section
      aria-labelledby="findings-summary-title"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div>
        <h2
          id="findings-summary-title"
          className="text-base font-semibold text-slate-900"
        >
          Findings Summary
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          Findings are advisory and require examiner review; they are not final
          coverage or fraud decisions.
        </p>
      </div>

      {!report && findings.length === 0 ? (
        <p className="mt-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
          No assessment report is available for this claim.
        </p>
      ) : report && findings.length === 0 ? (
        <p className="mt-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
          No findings were supplied.
        </p>
      ) : null}

      <div className="mt-4 space-y-3">
          {groupedFindings.map((group) => {
            const groupPresentation = severityPresentation(group.severity)
            return (
              <section
                key={group.severity}
                aria-label={`${groupPresentation.label} findings`}
                className="space-y-2"
              >
                <h3 className="text-sm font-semibold text-slate-800">
                  {groupPresentation.label}
                </h3>
                {group.findings.map((finding) => {
                  const presentation = severityPresentation(finding.severity)
                  const Icon = presentation.Icon
                  const sourceDocument =
                    finding.source_document ||
                    finding.supporting_evidence.find(
                      (evidence) => evidence.document_name,
                    )?.document_name
                  const pageReference =
                    finding.page_reference ??
                    finding.supporting_evidence.find(
                      (evidence) => evidence.page_number !== null,
                    )?.page_number

                  return (
                    <article
                      key={finding.finding_id}
                      className={`rounded-lg border p-4 ${presentation.className}`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <h4 className="text-sm font-semibold text-slate-900">
                            {finding.category}
                          </h4>
                          <span className="mt-1 inline-flex rounded bg-white/70 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                            AI-generated finding
                          </span>
                        </div>
                        <span className="inline-flex items-center gap-1 rounded-full border border-current/20 bg-white/70 px-2 py-0.5 text-xs font-medium">
                          <Icon className="h-3.5 w-3.5" />
                          {presentation.label}
                        </span>
                      </div>
                      <p className="mt-2 text-sm text-slate-700">
                        {finding.description}
                      </p>
                      <dl className="mt-3 grid gap-x-4 gap-y-1 text-xs text-slate-600 sm:grid-cols-2">
                        <div>
                          <dt className="inline font-semibold">
                            Related agent:{' '}
                          </dt>
                          <dd className="inline">
                            {AGENT_LABELS[finding.agent_name]}
                          </dd>
                        </div>
                        {sourceDocument && (
                          <div className="min-w-0">
                            <dt className="inline font-semibold">Source: </dt>
                            <dd className="inline break-words">
                              {sourceDocument}
                            </dd>
                          </div>
                        )}
                        {pageReference !== null &&
                          pageReference !== undefined && (
                            <div>
                              <dt className="inline font-semibold">Page: </dt>
                              <dd className="inline">{pageReference}</dd>
                            </div>
                          )}
                        {finding.confidence !== null && (
                          <div>
                            <dt className="inline font-semibold">
                              Confidence:{' '}
                            </dt>
                            <dd className="inline">{finding.confidence}</dd>
                          </div>
                        )}
                        {finding.uncertainty_note && (
                          <div className="sm:col-span-2">
                            <dt className="inline font-semibold">
                              Uncertainty:{' '}
                            </dt>
                            <dd className="inline">
                              {finding.uncertainty_note}
                            </dd>
                          </div>
                        )}
                      </dl>
                    </article>
                  )
                })}
              </section>
            )
          })}

          {errors.length > 0 && (
            <div
              role="alert"
              className="rounded-lg border border-rose-200 bg-rose-50 p-4"
            >
              <h3 className="text-sm font-semibold text-rose-950">
                Assessment errors
              </h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-rose-900">
                {errors.map((error, index) => (
                  <li key={`${error}-${index}`}>{error}</li>
                ))}
              </ul>
            </div>
          )}

          {warnings.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
              <h3 className="text-sm font-semibold text-amber-950">
                Warnings
              </h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-900">
                {warnings.map((warning, index) => (
                  <li key={`${warning}-${index}`}>{warning}</li>
                ))}
              </ul>
            </div>
          )}

          {unresolvedItems.length > 0 && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-4">
              <h3 className="text-sm font-semibold text-rose-950">
                Unresolved issues
              </h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-rose-900">
                {unresolvedItems.map((item, index) => (
                  <li key={`${item}-${index}`}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {report &&
            findings.length === 0 &&
            warnings.length === 0 &&
            errors.length === 0 &&
            unresolvedItems.length === 0 && (
              <p className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
                No findings, warnings, errors, or unresolved items were
                supplied.
              </p>
            )}
      </div>
    </section>
  )
}
