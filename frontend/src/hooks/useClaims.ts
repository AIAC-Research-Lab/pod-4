import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createClaim,
  deleteClaimDocument,
  getClaim,
  getClaimReport,
  getClaimStatus,
  listClaimDocuments,
  listClaims,
  runClaimAssessment,
  updateClaim,
  uploadClaimDocument,
} from '../api'
import type { ClaimCreateRequest, DocumentType } from '../types/api'

export const claimQueryKeys = {
  all: ['claims'] as const,
  detail: (claimId: string) => ['claims', claimId] as const,
  documents: (claimId: string) => ['claims', claimId, 'documents'] as const,
  status: (claimId: string) => ['claims', claimId, 'status'] as const,
  report: (claimId: string) => ['claims', claimId, 'report'] as const,
}

export function useClaims() {
  return useQuery({
    queryKey: claimQueryKeys.all,
    queryFn: ({ signal }) => listClaims(signal),
  })
}

export function useClaim(claimId: string | undefined) {
  return useQuery({
    queryKey: claimQueryKeys.detail(claimId ?? ''),
    queryFn: ({ signal }) => getClaim(claimId!, signal),
    enabled: Boolean(claimId),
  })
}

export function useCreateClaim() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: ClaimCreateRequest) => createClaim(payload),
    onSuccess: (created) => {
      queryClient.setQueryData(claimQueryKeys.detail(created.claim_id), created)
      void queryClient.invalidateQueries({ queryKey: claimQueryKeys.all })
    },
  })
}

export function useUpdateClaim(claimId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (payload: ClaimCreateRequest) => updateClaim(claimId, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(claimQueryKeys.detail(claimId), updated)
      void queryClient.invalidateQueries({ queryKey: claimQueryKeys.all })
    },
  })
}

export function useClaimDocuments(claimId: string | undefined) {
  return useQuery({
    queryKey: claimQueryKeys.documents(claimId ?? ''),
    queryFn: ({ signal }) => listClaimDocuments(claimId!, signal),
    enabled: Boolean(claimId),
  })
}

export function useClaimStatus(claimId: string | undefined) {
  return useQuery({
    queryKey: claimQueryKeys.status(claimId ?? ''),
    queryFn: ({ signal }) => getClaimStatus(claimId!, signal),
    enabled: Boolean(claimId),
  })
}

export function useClaimReport(
  claimId: string | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: claimQueryKeys.report(claimId ?? ''),
    queryFn: ({ signal }) => getClaimReport(claimId!, signal),
    enabled: Boolean(claimId) && enabled,
  })
}

export function useUploadClaimDocument(claimId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({
      documentType,
      file,
    }: {
      documentType: DocumentType
      file: File
    }) => uploadClaimDocument(claimId, documentType, file),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: claimQueryKeys.documents(claimId),
      })
    },
  })
}

export function useDeleteClaimDocument(claimId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (documentId: string) =>
      deleteClaimDocument(claimId, documentId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: claimQueryKeys.documents(claimId),
      })
    },
  })
}

export function useRunClaimAssessment(claimId: string) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () => runClaimAssessment(claimId),
    onSuccess: (result) => {
      queryClient.setQueryData(claimQueryKeys.detail(claimId), result.claim)
      queryClient.setQueryData(claimQueryKeys.report(claimId), result.report)
      void queryClient.invalidateQueries({ queryKey: claimQueryKeys.all })
      void queryClient.invalidateQueries({
        queryKey: claimQueryKeys.status(claimId),
      })
      void queryClient.invalidateQueries({
        queryKey: claimQueryKeys.report(claimId),
      })
    },
  })
}
