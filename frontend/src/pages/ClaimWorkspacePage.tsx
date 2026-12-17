import {
  ArrowLeft,
  Building2,
  Calendar,
  CreditCard,
  FilePlus2,
  LoaderCircle,
  Play,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiErrorAlert } from '../components/ApiErrorAlert'
import { AssessmentHistory } from '../components/AssessmentHistory'
import { AssessmentProgress } from '../components/AssessmentProgress'
import { AssessmentReportSummary } from '../components/AssessmentReportSummary'
import { DocumentListTable } from '../components/DocumentListTable'
import { DocumentUploadPanel } from '../components/DocumentUploadPanel'
import { EvidenceViewer } from '../components/EvidenceViewer'
import { ExaminerReviewPanel } from '../components/ExaminerReviewPanel'
import { ExpenseSummary } from '../components/ExpenseSummary'
import { FindingsSummary } from '../components/FindingsSummary'
import { ClaimStatusBadge } from '../components/StatusBadge'
import { isMockApiEnabled } from '../api'
import {
  useExaminerReview,
  useSaveExaminerReview,
} from '../hooks/useExaminerReview'
import {
  useClaim,
  useClaimDocuments,
  useClaimReport,
  useClaimStatus,
  useDeleteClaimDocument,
  useRunClaimAssessment,
} from '../hooks/useClaims'
import {
  formatDate,
  formatDateTime,
  formatMonetaryString,
} from '../utils/formatters'
import { getAssessmentFindings } from '../utils/assessment'
import { getClaimWorkflowPolicy } from '../utils/claimWorkflow'

export function ClaimWorkspacePage() {
  const { claimId } = useParams<{ claimId: string }>()
  const claimQuery = useClaim(claimId)
  const documentsQuery = useClaimDocuments(claimId)
  const statusQuery = useClaimStatus(claimId)
  const reportQuery = useClaimReport(
    claimId,
    statusQuery.data?.report_available ?? false,
  )
  const examinerReviewQuery = useExaminerReview(claimId)
  const saveExaminerReviewMutation = useSaveExaminerReview(claimId ?? '')
  const deleteDocumentMutation = useDeleteClaimDocument(claimId ?? '')
  const runAssessmentMutation = useRunClaimAssessment(claimId ?? '')

  const [sessionPreviewUrls, setSessionPreviewUrls] = useState<
    Record<string, string>
  >({})
  const [sessionFileSizes, setSessionFileSizes] = useState<
    Record<string, number>
  >({})
  const previewUrlsRef = useRef<Record<string, string>>({})

  useEffect(() => {
    previewUrlsRef.current = sessionPreviewUrls
  }, [sessionPreviewUrls])

  useEffect(() => {
    return () => {
      if (typeof URL.revokeObjectURL === 'function') {
        for (const url of Object.values(previewUrlsRef.current)) {
          URL.revokeObjectURL(url)
        }
      }
    }
  }, [])

  function handleDocumentUploaded(
    documentId: string,
    previewUrl: string,
    fileSize: number,
  ) {
    setSessionPreviewUrls((prev) => ({
      ...prev,
      [documentId]: previewUrl,
    }))
    setSessionFileSizes((prev) => ({
      ...prev,
      [documentId]: fileSize,
    }))
  }

  if (claimQuery.isLoading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading claim workspace...
      </div>
    )
  }

  if (claimQuery.isError || !claimQuery.data) {
    return (
      <div className="space-y-4">
        <Link
          to="/claims"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-sky-900 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Claims Queue
        </Link>
        <ApiErrorAlert
          error={claimQuery.error}
          title="Unable to Load Claim Workspace"
        />
      </div>
    )
  }

  const claim = claimQuery.data
  const documents = documentsQuery.data ?? []
  const currentStatus = statusQuery.data?.claim_status ?? claim.status
  const workflowPolicy = getClaimWorkflowPolicy(
    currentStatus,
    isMockApiEnabled(),
  )
  const canEditExistingClaim =
    statusQuery.isSuccess && workflowPolicy.canEditClaim
  const editUnavailableReason = statusQuery.isLoading
    ? 'Waiting for the current claim status before enabling edits.'
    : statusQuery.isError
      ? 'The current claim status could not be verified, so editing is unavailable.'
      : workflowPolicy.editUnavailableReason
  const canRecordSimulatedDecision =
    statusQuery.isSuccess && workflowPolicy.canRecordSimulatedDecision
  const decisionUnavailableReason = statusQuery.isError
    ? 'The current claim status could not be verified, so simulated decision recording is unavailable.'
    : workflowPolicy.decisionUnavailableReason
  const isAssessmentRunning =
    currentStatus === 'processing' || runAssessmentMutation.isPending
  const showAssessmentButton =
    currentStatus === 'submitted' ||
    currentStatus === 'processing' ||
    currentStatus === 'failed' ||
    runAssessmentMutation.isPending
  const canRunAssessment =
    (currentStatus === 'submitted' || currentStatus === 'failed') &&
    !isAssessmentRunning

  function handleRunAssessment() {
    if (!canRunAssessment) {
      return
    }
    runAssessmentMutation.mutate()
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-4">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-sky-900 hover:underline"
          >
            <ArrowLeft className="h-4 w-4" />
            Dashboard
          </Link>
          <Link
            to="/claims"
            className="text-sm font-medium text-slate-600 hover:text-sky-900 hover:underline"
          >
            Claims Queue
          </Link>
          <Link
            to="/claims/new"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-sky-900 hover:underline"
          >
            <FilePlus2 className="h-4 w-4" />
            New Claim
          </Link>
          {canEditExistingClaim ? (
            <Link
              to={`/claims/${claim.claim_id}/edit`}
              className="inline-flex items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-3 py-1.5 text-sm font-medium text-sky-900 hover:bg-sky-100"
            >
              Edit Existing Claim
            </Link>
          ) : (
            <div className="flex flex-col items-start">
              <button
                type="button"
                disabled
                title={editUnavailableReason ?? undefined}
                className="cursor-not-allowed rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-sm font-medium text-slate-500"
              >
                Edit Existing Claim
              </button>
              <span className="mt-1 max-w-xs text-[11px] text-slate-500">
                {editUnavailableReason}
              </span>
            </div>
          )}
        </div>
        <span className="font-mono text-xs text-slate-400">
          Claim ID: {claim.claim_id}
        </span>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
                {claim.claim_number}
              </h1>
              <ClaimStatusBadge status={currentStatus} />
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
              <span>
                Policy:{' '}
                <strong className="text-slate-900">{claim.policy_number}</strong>
              </span>
              <span>
                Patient Ref:{' '}
                <code className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-800">
                  {claim.patient_reference}
                </code>
              </span>
              <span>
                Claim created {formatDateTime(claim.created_at)}
              </span>
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 text-right">
            <div className="flex items-center justify-end gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              <CreditCard className="h-3.5 w-3.5" />
              Claimed Amount
            </div>
            <div className="mt-0.5 text-lg font-semibold text-slate-900 tabular-nums">
              {formatMonetaryString(claim.claimed_amount, claim.currency)}
            </div>
          </div>
        </div>

        <div className="mt-5 grid gap-3 border-t border-slate-200 pt-4 text-xs text-slate-600 sm:grid-cols-3">
          <div className="flex items-center gap-2">
            <Building2 className="h-4 w-4 text-slate-400" />
            <span>
              Hospital:{' '}
              <strong className="text-slate-800">
                {claim.hospital_name || 'Not specified'}
              </strong>
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Calendar className="h-4 w-4 text-slate-400" />
            <span className="tabular-nums">
              Admission:{' '}
              <strong className="text-slate-800">
                {formatDate(claim.admission_date)}
              </strong>
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Calendar className="h-4 w-4 text-slate-400" />
            <span className="tabular-nums">
              Discharge:{' '}
              <strong className="text-slate-800">
                {formatDate(claim.discharge_date)}
              </strong>
            </span>
          </div>
        </div>
      </section>

      <p
        role="note"
        className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs text-slate-700"
      >
        {workflowPolicy.statusMessage}
      </p>

      {showAssessmentButton && (
        <section
          aria-labelledby="assessment-action-title"
          className="rounded-xl border border-sky-200 bg-white p-5 shadow-xs"
        >
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2
                id="assessment-action-title"
                className="text-base font-semibold text-slate-900"
              >
                Claim Assessment Pipeline
              </h2>
              <p className="mt-1 text-xs text-slate-600">
                {isAssessmentRunning
                  ? 'Assessment is currently running across the 5-agent LangGraph pipeline. Duplicate requests are blocked until processing completes.'
                  : currentStatus === 'failed'
                    ? 'The previous assessment failed. You can re-run the assessment pipeline to generate an updated advisory report.'
                    : 'Trigger the 5-agent LangGraph assessment pipeline for this submitted claim. Produces an advisory report requiring human review.'}
              </p>
            </div>
            <button
              type="button"
              onClick={handleRunAssessment}
              disabled={!canRunAssessment}
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-sky-900 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-sky-800 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600"
            >
              {isAssessmentRunning ? (
                <>
                  <LoaderCircle className="h-4 w-4 animate-spin" />
                  Running Assessment...
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" />
                  {currentStatus === 'failed'
                    ? 'Retry Assessment'
                    : 'Run Assessment'}
                </>
              )}
            </button>
          </div>

          {runAssessmentMutation.isError && (
            <div className="mt-4">
              <ApiErrorAlert
                error={runAssessmentMutation.error}
                title="Unable to Run Assessment"
              />
            </div>
          )}
        </section>
      )}

      <DocumentUploadPanel
        claimId={claim.claim_id}
        disabled={!workflowPolicy.canUploadDocuments}
        onUploaded={handleDocumentUploaded}
      />

      {documentsQuery.isError && (
        <ApiErrorAlert
          error={documentsQuery.error}
          title="Unable to Load Claim Documents"
        />
      )}

      <DocumentListTable
        documents={documents}
        isLoading={documentsQuery.isLoading}
        sessionPreviewUrls={sessionPreviewUrls}
        sessionFileSizes={sessionFileSizes}
        assessmentGeneratedAt={reportQuery.data?.generated_at}
        assessmentHasRun={Boolean(
          reportQuery.data || statusQuery.data?.assessment_outcome,
        )}
        canRemoveDocuments={workflowPolicy.canRemoveUploadedDocuments}
        removeUnavailableReason={
          workflowPolicy.removalUnavailableReason ?? undefined
        }
        removeNotice={workflowPolicy.removalNotice ?? undefined}
        isRemovingDocument={deleteDocumentMutation.isPending}
        onRemoveDocument={(documentId) =>
          deleteDocumentMutation.mutate(documentId)
        }
      />

      {deleteDocumentMutation.isError && (
        <ApiErrorAlert
          error={deleteDocumentMutation.error}
          title="Unable to Remove Uploaded Document"
        />
      )}

      {statusQuery.isError && (
        <ApiErrorAlert
          error={statusQuery.error}
          title="Unable to Load Assessment Status"
        />
      )}
      {reportQuery.isError && (
        <ApiErrorAlert
          error={reportQuery.error}
          title="Unable to Load Assessment Report"
        />
      )}
      {statusQuery.isLoading ||
      (statusQuery.data?.report_available && reportQuery.isLoading) ? (
        <div className="rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-500">
          Loading assessment details...
        </div>
      ) : (
        <>
          <AssessmentReportSummary
            report={reportQuery.data}
            status={statusQuery.data}
          />
          <AssessmentProgress
            status={statusQuery.data}
            report={reportQuery.data}
          />
          <FindingsSummary
            report={reportQuery.data}
            status={statusQuery.data}
          />
          <EvidenceViewer
            documents={documents}
            report={reportQuery.data}
            status={statusQuery.data}
            sessionPreviewUrls={sessionPreviewUrls}
          />
          <ExpenseSummary
            claimedAmount={claim.claimed_amount}
            currency={claim.currency}
            report={reportQuery.data}
          />
        </>
      )}
      <ExaminerReviewPanel
        findings={getAssessmentFindings(reportQuery.data, statusQuery.data)}
        review={examinerReviewQuery.data}
        isLoading={examinerReviewQuery.isLoading}
        isSaving={saveExaminerReviewMutation.isPending}
        error={examinerReviewQuery.error}
        saveError={saveExaminerReviewMutation.error}
        onSave={(update) => saveExaminerReviewMutation.mutate(update)}
        canRecordSimulatedDecision={canRecordSimulatedDecision}
        decisionUnavailableReason={
          statusQuery.isLoading
            ? 'Waiting for the current claim status before enabling simulated decision recording.'
            : decisionUnavailableReason ?? undefined
        }
      />
      <AssessmentHistory
        report={reportQuery.data}
        status={statusQuery.data}
        review={examinerReviewQuery.data}
      />
    </div>
  )
}
