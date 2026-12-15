import {
  AlertCircle,
  CheckCircle2,
  Circle,
  LoaderCircle,
} from 'lucide-react'
import type {
  AgentExecutionStatus,
  AgentName,
  AssessmentReport,
  ClaimStatusResponse,
} from '../types/api'
import { examinerAssessmentMessages } from '../utils/assessmentMessages'
import { getAssessmentAgentResults } from '../utils/assessment'

const AGENT_LABELS: Record<AgentName | 'supervisor', string> = {
  document_intelligence: 'Document Intelligence',
  policy_interpretation: 'Policy Interpretation',
  medical_verification: 'Medical Record Verification',
  anomaly_detection: 'Fraud and Anomaly Detection',
  expense_assessment: 'Expense Assessment',
  supervisor: 'Supervisor',
}

const AGENT_ORDER: (AgentName | 'supervisor')[] = [
  'document_intelligence',
  'policy_interpretation',
  'medical_verification',
  'anomaly_detection',
  'expense_assessment',
  'supervisor',
]

type DisplayStatus =
  | 'Not Started'
  | 'Processing'
  | 'Completed'
  | 'Failed'
  | 'Requires Attention'

function displayStatus(status?: AgentExecutionStatus): DisplayStatus {
  switch (status) {
    case 'running':
      return 'Processing'
    case 'completed':
      return 'Completed'
    case 'completed_with_warnings':
      return 'Requires Attention'
    case 'failed':
      return 'Failed'
    default:
      return 'Not Started'
  }
}

const STATUS_STYLES: Record<DisplayStatus, string> = {
  'Not Started': 'border-slate-200 bg-slate-50 text-slate-600',
  Processing: 'border-sky-200 bg-sky-50 text-sky-900',
  Completed: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  Failed: 'border-rose-200 bg-rose-50 text-rose-800',
  'Requires Attention': 'border-amber-200 bg-amber-50 text-amber-900',
}

function StatusIcon({ status }: { status: DisplayStatus }) {
  const className = 'h-4 w-4 shrink-0'
  switch (status) {
    case 'Processing':
      return <LoaderCircle className={`${className} animate-spin`} />
    case 'Completed':
      return <CheckCircle2 className={className} />
    case 'Failed':
    case 'Requires Attention':
      return <AlertCircle className={className} />
    default:
      return <Circle className={className} />
  }
}

export function AssessmentProgress({
  status,
  report,
}: {
  status?: ClaimStatusResponse
  report?: AssessmentReport
}) {
  const results = getAssessmentAgentResults(report, status)
  const outcome = status?.assessment_outcome ?? report?.assessment_outcome
  const outcomeLabel =
    outcome === 'failed'
      ? 'Assessment failed'
      : outcome === 'partially_completed'
        ? 'Assessment partially completed'
        : outcome === 'completed'
          ? 'Assessment completed'
          : null
  const outcomeStyle =
    outcome === 'failed'
      ? 'border-rose-200 bg-rose-50 text-rose-900'
      : outcome === 'partially_completed'
        ? 'border-amber-200 bg-amber-50 text-amber-900'
        : 'border-emerald-200 bg-emerald-50 text-emerald-800'

  return (
    <section
      aria-labelledby="assessment-progress-title"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2
            id="assessment-progress-title"
            className="text-base font-semibold text-slate-900"
          >
            Agent Assessment Progress
          </h2>
          <p className="mt-1 text-xs text-slate-600">
            Read-only API/mock status. Opening this workspace does not start an
            assessment.
          </p>
        </div>
        <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-semibold text-slate-600">
          Synthetic / advisory
        </span>
      </div>

      {outcomeLabel && (
        <p
          className={`mt-4 inline-flex rounded-full border px-3 py-1 text-xs font-semibold ${outcomeStyle}`}
        >
          {outcomeLabel}
        </p>
      )}

      <ul className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {AGENT_ORDER.map((agentName) => {
          const result =
            agentName === 'supervisor' ? undefined : results[agentName]
          const currentStatus = displayStatus(result?.status)
          const errors = examinerAssessmentMessages(result?.errors ?? [])
          const warnings = examinerAssessmentMessages(result?.warnings ?? [])

          return (
            <li
              key={agentName}
              className="flex min-w-0 flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3.5 py-3"
            >
              <span className="min-w-0 text-sm font-medium text-slate-800">
                {AGENT_LABELS[agentName]}
              </span>
              {agentName === 'supervisor' && !result && (
                <span className="w-full text-xs text-slate-500">
                  No supervisor result was supplied.
                </span>
              )}
              <span
                className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${STATUS_STYLES[currentStatus]}`}
              >
                <StatusIcon status={currentStatus} />
                {currentStatus}
              </span>
              {result && (
                <div className="w-full space-y-2 border-t border-slate-100 pt-2">
                  {result.summary && (
                    <p className="text-xs text-slate-600">{result.summary}</p>
                  )}
                  {errors.length > 0 && (
                    <div
                      role="alert"
                      className="rounded-md border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-900"
                    >
                      <p className="font-semibold">Agent errors</p>
                      <ul className="mt-1 list-disc space-y-1 pl-4">
                        {errors.map((error, index) => (
                          <li key={`${error}-${index}`}>{error}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {warnings.length > 0 && (
                    <div className="rounded-md border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
                      <p className="font-semibold">Agent warnings</p>
                      <ul className="mt-1 list-disc space-y-1 pl-4">
                        {warnings.map((warning, index) => (
                          <li key={`${warning}-${index}`}>{warning}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
