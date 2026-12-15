import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiErrorAlert } from '../components/ApiErrorAlert'
import { NewClaimForm } from '../components/NewClaimForm'
import { ClaimStatusBadge } from '../components/StatusBadge'
import { isMockApiEnabled } from '../api'
import {
  useClaim,
  useClaimStatus,
  useUpdateClaim,
} from '../hooks/useClaims'
import type { ClaimFormValues } from '../utils/validation'
import { getClaimWorkflowPolicy } from '../utils/claimWorkflow'
import type { ClaimCreateRequest } from '../types/api'

export function EditClaimPage() {
  const { claimId } = useParams<{ claimId: string }>()
  const navigate = useNavigate()
  const claimQuery = useClaim(claimId)
  const statusQuery = useClaimStatus(claimId)
  const updateClaimMutation = useUpdateClaim(claimId ?? '')
  const [submitError, setSubmitError] = useState<unknown>(null)

  if (claimQuery.isLoading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading existing claim...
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
          title="Unable to Load Existing Claim"
        />
      </div>
    )
  }

  const claim = claimQuery.data
  const currentStatus = statusQuery.data?.claim_status ?? claim.status
  const policy = getClaimWorkflowPolicy(currentStatus, isMockApiEnabled())
  const editUnavailableReason = statusQuery.isLoading
    ? 'Waiting for the current claim status before enabling edits.'
    : statusQuery.isError
      ? 'The current claim status could not be verified, so editing is unavailable.'
      : policy.editUnavailableReason
  const initialValues: ClaimFormValues = {
    claim_number: claim.claim_number,
    policy_number: claim.policy_number,
    patient_reference: claim.patient_reference,
    hospital_name: claim.hospital_name ?? '',
    admission_date: claim.admission_date ?? '',
    discharge_date: claim.discharge_date ?? '',
    claimed_amount: claim.claimed_amount,
    currency: claim.currency,
  }

  async function handleSubmit(payload: ClaimCreateRequest) {
    setSubmitError(null)
    try {
      await updateClaimMutation.mutateAsync(payload)
      navigate(`/claims/${claim.claim_id}`)
    } catch (error) {
      setSubmitError(error)
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Link
        to={`/claims/${claim.claim_id}`}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-sky-900 hover:underline"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to Claim Workspace
      </Link>

      <div className="rounded-lg border border-sky-200 bg-sky-50 p-4 text-sm text-sky-950">
        <div className="flex flex-wrap items-center gap-2">
          <span>
            Claim ID <code className="font-mono">{claim.claim_id}</code>
          </span>
          <ClaimStatusBadge status={currentStatus} />
        </div>
        <p className="mt-2">
          {policy.canEditClaim
            ? 'The existing claim will be updated in the frontend mock store; no duplicate is created. Existing documents, status, and metadata are preserved. Changes are in memory and disappear after a page reload.'
            : 'No changes have been made. The existing claim and its documents remain untouched.'}
        </p>
        <p className="mt-2 text-xs">{policy.statusMessage}</p>
      </div>

      {statusQuery.isError && (
        <ApiErrorAlert
          error={statusQuery.error}
          title="Unable to Verify Claim Status"
        />
      )}

      {!policy.canEditClaim ? (
        <div
          role="status"
          className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950"
        >
          {editUnavailableReason}
        </div>
      ) : (
        statusQuery.isSuccess ? (
          <NewClaimForm
            mode="edit"
            initialValues={initialValues}
            onSubmit={handleSubmit}
            isSubmitting={updateClaimMutation.isPending}
            submitError={submitError}
            cancelTo={`/claims/${claim.claim_id}`}
          />
        ) : (
          <div
            role="status"
            className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950"
          >
            {editUnavailableReason}
          </div>
        )
      )}
    </div>
  )
}
