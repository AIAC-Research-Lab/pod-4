import type {
  AgentExecutionStatus,
  AgentName,
  AssessmentReport,
  ClaimStatusResponse,
} from '../types/api'
import type { ExaminerReviewRecord } from '../types/examinerReview'
import { getAssessmentAgentResults } from '../utils/assessment'
import { formatDateTime } from '../utils/formatters'

const AGENT_LABELS: Record<AgentName, string> = {
  document_intelligence: 'Document Intelligence',
  medical_verification: 'Medical Record Verification',
  policy_interpretation: 'Policy Interpretation',
  anomaly_detection: 'Fraud and Anomaly Detection',
  expense_assessment: 'Expense Assessment',
}

const STATUS_LABELS: Record<AgentExecutionStatus, string> = {
  pending: 'Not Started',
  running: 'Processing',
  completed: 'Completed',
  completed_with_warnings: 'Completed with warnings',
  failed: 'Failed',
  skipped: 'Skipped',
}

interface HistoryEvent {
  id: string
  label: string
  status: string
  timestamp: string
  simulated?: boolean
}

export function AssessmentHistory({
  report,
  status,
  review,
}: {
  report?: AssessmentReport
  status?: ClaimStatusResponse
  review?: ExaminerReviewRecord
}) {
  const events: HistoryEvent[] = []

  if (report?.generated_at) {
    events.push({
      id: `report-${report.report_id}`,
      label: 'Assessment report generated',
      status: report.assessment_outcome.replaceAll('_', ' '),
      timestamp: report.generated_at,
    })
  }

  for (const [agentName, result] of Object.entries(
    getAssessmentAgentResults(report, status),
  )) {
    if (result?.executed_at) {
      events.push({
        id: `agent-${agentName}-${result.executed_at}`,
        label: `${AGENT_LABELS[agentName as AgentName]} result`,
        status: STATUS_LABELS[result.status],
        timestamp: result.executed_at,
      })
    }
  }

  if (review?.updatedAt) {
    const decisionIsPending = review.decision === 'pending'
    events.push({
      id: `review-${review.updatedAt}`,
      label: decisionIsPending
        ? 'Simulated review kept pending'
        : review.decision
          ? 'Simulated examiner decision recorded'
          : 'Simulated examiner notes saved',
      status:
        !review.decision || decisionIsPending
          ? 'Pending review'
          : `Completed · ${review.decision.replaceAll('_', ' ')}`,
      timestamp: review.updatedAt,
      simulated: true,
    })
  }

  events.sort((left, right) => {
    const leftTime = Date.parse(left.timestamp)
    const rightTime = Date.parse(right.timestamp)
    if (Number.isNaN(leftTime) || Number.isNaN(rightTime)) {
      return 0
    }
    return leftTime - rightTime
  })

  return (
    <section
      aria-labelledby="assessment-history-title"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div>
        <h2
          id="assessment-history-title"
          className="text-base font-semibold text-slate-900"
        >
          Assessment History
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          Only supplied assessment timestamps and actual simulated examiner
          actions are shown.
        </p>
      </div>

      {events.length === 0 ? (
        <p className="mt-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
          No assessment history events were supplied.
        </p>
      ) : (
        <ol className="mt-4 divide-y divide-slate-100">
          {events.map((event) => (
            <li
              key={event.id}
              className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
            >
              <div>
                <p className="text-sm font-medium text-slate-900">
                  {event.label}
                  {event.simulated && (
                    <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-900">
                      Simulated
                    </span>
                  )}
                </p>
                <p className="text-xs capitalize text-slate-600">
                  Status: {event.status}
                </p>
              </div>
              <time
                dateTime={event.timestamp}
                className="text-xs tabular-nums text-slate-500"
              >
                {formatDateTime(event.timestamp)}
              </time>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
