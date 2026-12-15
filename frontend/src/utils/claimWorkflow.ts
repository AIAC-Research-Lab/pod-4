import type { ClaimStatus } from '../types/api'

export interface ClaimWorkflowPolicy {
  canEditClaim: boolean
  canRecordSimulatedDecision: boolean
  canUploadDocuments: boolean
  canRemoveUploadedDocuments: boolean
  statusMessage: string
  editUnavailableReason: string | null
  decisionUnavailableReason: string | null
  uploadUnavailableReason: string | null
  removalUnavailableReason: string | null
  removalNotice: string | null
}

export function getClaimWorkflowPolicy(
  status: ClaimStatus,
  mockMode: boolean,
): ClaimWorkflowPolicy {
  const canEditByStatus =
    status === 'submitted' ||
    status === 'pending_human_review' ||
    status === 'failed'
  const canEditClaim = mockMode && canEditByStatus
  const canRecordSimulatedDecision = status === 'pending_human_review'
  const canUploadDocuments = status !== 'processing'
  const canRemoveUploadedDocuments = mockMode && status === 'submitted'

  const statusMessages: Record<ClaimStatus, string> = {
    submitted: mockMode
      ? 'This claim is submitted and has not entered assessment processing. Mock-mode edits and document changes do not start an assessment.'
      : 'This claim is submitted and has not entered assessment processing. Documents may be uploaded; existing-claim edits are unavailable until an update API is configured.',
    processing:
      'This claim is processing. Claim edits, document changes, and simulated decisions are unavailable while processing is active.',
    pending_human_review: mockMode
      ? 'This claim is pending human review. Any mock-mode edits or new evidence may not be reflected in the existing assessment; no reassessment starts automatically.'
      : 'This claim is pending human review. New evidence may not be reflected in the existing assessment; existing-claim edits are unavailable because no update API is configured.',
    human_reviewed:
      'This claim is marked human reviewed. The frontend has no reopen workflow; new evidence may be added but does not reopen or reassess the claim.',
    failed: mockMode
      ? 'This claim has a failed assessment. Supplied errors remain visible; mock-mode corrections do not clear the failure or trigger a retry.'
      : 'This claim has a failed assessment. Supplied errors remain visible; no automatic retry occurs, and existing-claim edits are unavailable until an update API is configured.',
  }

  let editUnavailableReason: string | null = null
  if (!mockMode) {
    editUnavailableReason =
      'Existing-claim editing is unavailable outside frontend mock mode because no claim-update API is configured.'
  } else if (status === 'processing') {
    editUnavailableReason =
      'Claim details cannot be edited while assessment processing is active.'
  } else if (status === 'human_reviewed') {
    editUnavailableReason =
      'This claim is already marked human reviewed, and no reopen workflow is available.'
  }

  let decisionUnavailableReason: string | null = null
  if (!canRecordSimulatedDecision) {
    decisionUnavailableReason =
      'Simulated examiner decisions are available only while a claim is pending human review.'
  }

  const uploadUnavailableReason =
    canUploadDocuments
      ? null
      : 'Documents cannot be uploaded while assessment processing is active.'

  let removalUnavailableReason: string | null = null
  if (!mockMode) {
    removalUnavailableReason =
      'Uploaded-document removal is unavailable outside frontend mock mode because no document-delete API is configured.'
  } else if (status !== 'submitted') {
    removalUnavailableReason =
      'Uploaded documents can be removed only while a claim is submitted and before assessment begins.'
  }
  const removalNotice = canRemoveUploadedDocuments
    ? 'Removal changes the frontend mock store only and is lost after a page reload.'
    : null

  return {
    canEditClaim,
    canRecordSimulatedDecision,
    canUploadDocuments,
    canRemoveUploadedDocuments,
    statusMessage: statusMessages[status],
    editUnavailableReason,
    decisionUnavailableReason,
    uploadUnavailableReason,
    removalUnavailableReason,
    removalNotice,
  }
}
