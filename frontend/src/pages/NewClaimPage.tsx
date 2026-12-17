import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { uploadClaimDocument } from '../api'
import {
  DocumentUploadPanel,
  type StagedDocument,
} from '../components/DocumentUploadPanel'
import { NewClaimForm } from '../components/NewClaimForm'
import { claimQueryKeys, useCreateClaim } from '../hooks/useClaims'
import type { ClaimCreateRequest } from '../types/api'

export function NewClaimPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const createClaimMutation = useCreateClaim()
  const [stagedDocuments, setStagedDocuments] = useState<StagedDocument[]>([])
  const [isUploadingStaged, setIsUploadingStaged] = useState(false)
  const [createdClaimIdOnUploadError, setCreatedClaimIdOnUploadError] =
    useState<string | null>(null)
  const [submissionError, setSubmissionError] = useState<unknown>(null)

  async function handleFormSubmit(payload: ClaimCreateRequest) {
    setSubmissionError(null)
    setCreatedClaimIdOnUploadError(null)

    let createdClaimId = ''
    try {
      const created = await createClaimMutation.mutateAsync(payload)
      createdClaimId = created.claim_id
    } catch (err) {
      setSubmissionError(err)
      return
    }

    if (stagedDocuments.length > 0) {
      setIsUploadingStaged(true)
      try {
        for (const item of stagedDocuments) {
          await uploadClaimDocument(
            createdClaimId,
            item.documentType,
            item.file,
          )
        }
        await queryClient.invalidateQueries({
          queryKey: claimQueryKeys.documents(createdClaimId),
        })
      } catch (err) {
        setCreatedClaimIdOnUploadError(createdClaimId)
        setSubmissionError(err)
        setIsUploadingStaged(false)
        return
      } finally {
        setIsUploadingStaged(false)
      }
    }

    navigate(`/claims/${createdClaimId}`)
  }

  const isBusy = createClaimMutation.isPending || isUploadingStaged
  const submitLabel =
    stagedDocuments.length > 0
      ? `Create Claim & Upload ${stagedDocuments.length} PDF${stagedDocuments.length > 1 ? 's' : ''}`
      : 'Create Claim & Open Workspace'

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Link
        to="/"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-sky-900 hover:underline"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to Dashboard
      </Link>

      {createdClaimIdOnUploadError && (
        <div
          className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950"
          role="alert"
        >
          Claim was registered, but uploading one or more staged PDFs failed.{' '}
          <Link
            to={`/claims/${createdClaimIdOnUploadError}`}
            className="font-semibold text-sky-900 underline"
          >
            Open the claim workspace
          </Link>{' '}
          to retry uploading documents without creating a duplicate claim.
        </div>
      )}

      <NewClaimForm
        onSubmit={handleFormSubmit}
        isSubmitting={isBusy}
        submitError={submissionError}
        submitLabel={submitLabel}
        extraSection={
          <DocumentUploadPanel
            disabled={isBusy}
            stagedDocuments={stagedDocuments}
            onStagedDocumentsChange={setStagedDocuments}
          />
        }
      />
    </div>
  )
}
