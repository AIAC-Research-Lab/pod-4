import type {
  AssessmentReport,
  AssessmentRunResponse,
  Claim,
  ClaimCreateRequest,
  ClaimListResponse,
  ClaimStatusResponse,
  DocumentRecord,
  DocumentType,
  DocumentUploadResponse,
} from '../types/api'
import {
  API_V1_PREFIX,
  ApiClientError,
  isMockApiEnabled,
  requestJson,
} from './client'
import {
  mockCreateClaim,
  mockDeleteClaimDocument,
  mockGetClaim,
  mockGetClaimReport,
  mockGetClaimStatus,
  mockListClaimDocuments,
  mockListClaims,
  mockRunClaimAssessment,
  mockUpdateClaim,
  mockUploadClaimDocument,
} from './mockService'

export function listClaims(signal?: AbortSignal): Promise<ClaimListResponse> {
  if (isMockApiEnabled()) {
    return mockListClaims()
  }
  return requestJson<ClaimListResponse>(`${API_V1_PREFIX}/claims`, {
    method: 'GET',
    signal,
  })
}

export function createClaim(payload: ClaimCreateRequest): Promise<Claim> {
  if (isMockApiEnabled()) {
    return mockCreateClaim(payload)
  }
  return requestJson<Claim>(`${API_V1_PREFIX}/claims`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getClaim(claimId: string, signal?: AbortSignal): Promise<Claim> {
  if (isMockApiEnabled()) {
    return mockGetClaim(claimId)
  }
  return requestJson<Claim>(`${API_V1_PREFIX}/claims/${claimId}`, {
    method: 'GET',
    signal,
  })
}

export function updateClaim(
  claimId: string,
  payload: ClaimCreateRequest,
): Promise<Claim> {
  if (isMockApiEnabled()) {
    return mockUpdateClaim(claimId, payload)
  }
  throw new ApiClientError(
    'Existing-claim editing is unavailable because no claim-update API is configured.',
    {
      status: 501,
      errorCode: 'claim_update_unavailable',
    },
  )
}

export function listClaimDocuments(
  claimId: string,
  signal?: AbortSignal,
): Promise<DocumentRecord[]> {
  if (isMockApiEnabled()) {
    return mockListClaimDocuments(claimId)
  }
  return requestJson<DocumentRecord[]>(
    `${API_V1_PREFIX}/claims/${claimId}/documents`,
    {
      method: 'GET',
      signal,
    },
  )
}

export function deleteClaimDocument(
  claimId: string,
  documentId: string,
): Promise<void> {
  if (isMockApiEnabled()) {
    return mockDeleteClaimDocument(claimId, documentId)
  }
  throw new ApiClientError(
    'Uploaded-document removal is unavailable because no document-delete API is configured.',
    {
      status: 501,
      errorCode: 'document_delete_unavailable',
    },
  )
}

export function uploadClaimDocument(
  claimId: string,
  documentType: DocumentType,
  file: File,
): Promise<DocumentUploadResponse> {
  if (isMockApiEnabled()) {
    return mockUploadClaimDocument(claimId, documentType, file)
  }
  const formData = new FormData()
  formData.append('document_type', documentType)
  formData.append('file', file)

  return requestJson<DocumentUploadResponse>(
    `${API_V1_PREFIX}/claims/${claimId}/documents`,
    {
      method: 'POST',
      body: formData,
    },
  )
}

export function runClaimAssessment(
  claimId: string,
): Promise<AssessmentRunResponse> {
  if (isMockApiEnabled()) {
    return mockRunClaimAssessment(claimId)
  }
  return requestJson<AssessmentRunResponse>(
    `${API_V1_PREFIX}/claims/${claimId}/assess`,
    {
      method: 'POST',
    },
  )
}

export function getClaimStatus(
  claimId: string,
  signal?: AbortSignal,
): Promise<ClaimStatusResponse> {
  if (isMockApiEnabled()) {
    return mockGetClaimStatus(claimId)
  }
  return requestJson<ClaimStatusResponse>(
    `${API_V1_PREFIX}/claims/${claimId}/status`,
    {
      method: 'GET',
      signal,
    },
  )
}

export function getClaimReport(
  claimId: string,
  signal?: AbortSignal,
): Promise<AssessmentReport> {
  if (isMockApiEnabled()) {
    return mockGetClaimReport(claimId)
  }
  return requestJson<AssessmentReport>(
    `${API_V1_PREFIX}/claims/${claimId}/report`,
    {
      method: 'GET',
      signal,
    },
  )
}
