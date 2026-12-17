import { useEffect, useState, type FormEvent } from 'react'
import { ApiErrorAlert } from './ApiErrorAlert'
import type { Finding } from '../types/api'
import type {
  ExaminerReviewRecord,
  ExaminerReviewUpdate,
  SimulatedExaminerDecision,
} from '../types/examinerReview'
import { formatDateTime } from '../utils/formatters'

const DECISIONS: {
  value: SimulatedExaminerDecision
  label: string
}[] = [
  { value: 'pending', label: 'Keep Pending Review (SIMULATED)' },
  { value: 'approve', label: 'Approve (SIMULATED)' },
  { value: 'reject', label: 'Reject (SIMULATED)' },
  { value: 'request_information', label: 'Request information (SIMULATED)' },
  { value: 'continue_review', label: 'Continue review (SIMULATED)' },
]

export function ExaminerReviewPanel({
  findings,
  review,
  isLoading,
  isSaving,
  error,
  saveError,
  onSave,
  canRecordSimulatedDecision = true,
  decisionUnavailableReason,
}: {
  findings: Finding[]
  review?: ExaminerReviewRecord
  isLoading: boolean
  isSaving: boolean
  error?: unknown
  saveError?: unknown
  onSave: (update: ExaminerReviewUpdate) => void
  canRecordSimulatedDecision?: boolean
  decisionUnavailableReason?: string
}) {
  const [notes, setNotes] = useState('')
  const [observations, setObservations] = useState<Record<string, string>>({})
  const [selectedDecision, setSelectedDecision] =
    useState<SimulatedExaminerDecision | ''>('')

  useEffect(() => {
    if (!review) {
      return
    }
    setNotes(review.notes)
    setObservations(review.findingObservations)
    setSelectedDecision(review.decision ?? '')
  }, [review])

  function saveNotes(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSave({
      notes,
      findingObservations: observations,
    })
  }

  function recordDecision(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedDecision || !canRecordSimulatedDecision) {
      return
    }
    onSave({
      notes,
      findingObservations: observations,
      decision: selectedDecision,
    })
  }

  const isDisabled = isLoading || isSaving || !review

  return (
    <section
      aria-labelledby="examiner-review-title"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div>
        <h2
          id="examiner-review-title"
          className="text-base font-semibold text-slate-900"
        >
          Human Examiner Review
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          Record examiner notes separately from assessment findings.
        </p>
      </div>

      <div
        role="note"
        className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950"
      >
        <strong>SIMULATED REVIEW ONLY.</strong> No real insurance decision is
        being recorded. Notes and decisions are stored in frontend memory only
        and disappear after a page reload.
      </div>

      {review?.status === 'completed' ? (
        <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
          Simulated review completed
          {review.decision && (
            <span>
              : {DECISIONS.find((item) => item.value === review.decision)?.label}
            </span>
          )}
        </div>
      ) : (
        <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
          Review status: Pending review
          {review?.decision === 'pending' && (
            <span> · Keep Pending Review (SIMULATED)</span>
          )}
        </div>
      )}

      {review?.updatedAt && (
        <p className="mt-2 text-xs text-slate-500">
          Last simulated review update: {formatDateTime(review.updatedAt)}
        </p>
      )}

      {isLoading ? (
        <p className="mt-4 text-sm text-slate-500">
          Loading simulated examiner review...
        </p>
      ) : (
        <>
          {error && (
            <div className="mt-4">
              <ApiErrorAlert
                error={error}
                title="Unable to Load Examiner Review"
              />
            </div>
          )}
          {saveError && (
            <div className="mt-4">
              <ApiErrorAlert
                error={saveError}
                title="Unable to Save Simulated Review"
              />
            </div>
          )}

          <form onSubmit={saveNotes} className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="examiner-review-notes"
                className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
              >
                Examiner notes
              </label>
              <textarea
                id="examiner-review-notes"
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                disabled={isDisabled}
                rows={4}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                placeholder="Enter examiner notes for this simulated review."
              />
            </div>

            <div className="space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">
                Finding observations
              </h3>
              {findings.length === 0 ? (
                <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">
                  No findings are available for examiner observations.
                </p>
              ) : (
                findings.map((finding) => (
                  <div
                    key={finding.finding_id}
                    className="rounded-lg border border-slate-200 p-3"
                  >
                    <p className="text-sm font-medium text-slate-900">
                      {finding.category}
                    </p>
                    <label
                      htmlFor={`examiner-observation-${finding.finding_id}`}
                      className="mt-2 mb-1 block text-xs font-medium text-slate-600"
                    >
                      Examiner observation (separate from AI-generated finding)
                    </label>
                    <textarea
                      id={`examiner-observation-${finding.finding_id}`}
                      value={observations[finding.finding_id] ?? ''}
                      onChange={(event) =>
                        setObservations((current) => ({
                          ...current,
                          [finding.finding_id]: event.target.value,
                        }))
                      }
                      disabled={isDisabled}
                      rows={2}
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                    />
                  </div>
                ))
              )}
            </div>

            <button
              type="submit"
              disabled={isDisabled}
              className="inline-flex items-center rounded-lg border border-sky-200 bg-sky-50 px-4 py-2 text-sm font-semibold text-sky-900 hover:bg-sky-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Save SIMULATED notes and observations
            </button>
          </form>

          <form
            onSubmit={recordDecision}
            className="mt-5 border-t border-slate-200 pt-4"
          >
            {!canRecordSimulatedDecision && decisionUnavailableReason && (
              <p className="mb-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                {decisionUnavailableReason}
              </p>
            )}
            <label
              htmlFor="simulated-examiner-decision"
              className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Examiner decision (SIMULATED)
            </label>
            <div className="flex flex-col gap-3 sm:flex-row">
              <select
                id="simulated-examiner-decision"
                value={selectedDecision}
                onChange={(event) => {
                  const selected = DECISIONS.find(
                    (decision) => decision.value === event.target.value,
                  )
                  setSelectedDecision(selected?.value ?? '')
                }}
                disabled={isDisabled || !canRecordSimulatedDecision}
                className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
              >
                <option value="">Select a SIMULATED decision</option>
                {DECISIONS.map((decision) => (
                  <option key={decision.value} value={decision.value}>
                    {decision.label}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={
                  isDisabled ||
                  !canRecordSimulatedDecision ||
                  !selectedDecision
                }
                className="rounded-lg bg-sky-900 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-800 disabled:cursor-not-allowed disabled:bg-slate-300"
              >
                Record SIMULATED decision
              </button>
            </div>
          </form>
        </>
      )}
    </section>
  )
}
