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
  HealthResponse,
} from '../types/api'
import type {
  ExaminerReviewRecord,
  ExaminerReviewUpdate,
} from '../types/examinerReview'
import { ApiClientError } from './client'
import {
  MOCK_CLAIMS,
  MOCK_DOCUMENTS_BY_CLAIM,
  MOCK_HEALTH,
  MOCK_REPORTS_BY_CLAIM,
  MOCK_STATUS_BY_CLAIM,
} from './mockData'

let claimsStore: Claim[] = []
let documentsStore: Record<string, DocumentRecord[]> = {}
let statusStore: Record<string, ClaimStatusResponse> = {}
let reportStore: Record<string, AssessmentReport> = {}
let examinerReviewStore: Record<string, ExaminerReviewRecord> = {}

function clone<T>(value: T): T {
  return structuredClone(value)
}

export function resetMockStore(): void {
  claimsStore = clone(MOCK_CLAIMS)
  documentsStore = clone(MOCK_DOCUMENTS_BY_CLAIM)
  statusStore = clone(MOCK_STATUS_BY_CLAIM)
  reportStore = clone(MOCK_REPORTS_BY_CLAIM)
  examinerReviewStore = {}
}

resetMockStore()

function createMockUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `mock-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`
}

function nowIso(): string {
  return new Date().toISOString()
}

export async function mockFetchHealth(): Promise<HealthResponse> {
  return clone(MOCK_HEALTH)
}

export async function mockListClaims(): Promise<ClaimListResponse> {
  const ordered = [...claimsStore].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  )
  return {
    items: clone(ordered),
    total: ordered.length,
  }
}

export async function mockGetClaim(claimId: string): Promise<Claim> {
  const found = claimsStore.find((c) => c.claim_id === claimId)
  if (!found) {
    throw new ApiClientError(`Claim '${claimId}' was not found.`, {
      status: 404,
      errorCode: 'claim_not_found',
    })
  }
  return clone(found)
}

export async function mockCreateClaim(
  payload: ClaimCreateRequest,
): Promise<Claim> {
  const normalizedNumber = payload.claim_number.trim()
  if (claimsStore.some((c) => c.claim_number === normalizedNumber)) {
    throw new ApiClientError(
      `Claim number '${normalizedNumber}' already exists.`,
      {
        status: 409,
        errorCode: 'duplicate_claim_number',
      },
    )
  }

  const timestamp = nowIso()
  const claim: Claim = {
    claim_id: createMockUuid(),
    claim_number: normalizedNumber,
    policy_number: payload.policy_number.trim(),
    patient_reference: payload.patient_reference.trim(),
    hospital_name: payload.hospital_name?.trim() || null,
    admission_date: payload.admission_date || null,
    discharge_date: payload.discharge_date || null,
    claimed_amount: payload.claimed_amount?.trim() || '0.00',
    currency: (payload.currency ?? 'INR').trim().toUpperCase(),
    status: 'submitted',
    metadata: payload.metadata ?? {},
    created_at: timestamp,
    updated_at: timestamp,
  }

  claimsStore.unshift(claim)
  documentsStore[claim.claim_id] = []
  return clone(claim)
}

export async function mockUpdateClaim(
  claimId: string,
  payload: ClaimCreateRequest,
): Promise<Claim> {
  const existing = await mockGetClaim(claimId)
  const currentStatus = statusStore[claimId]?.claim_status ?? existing.status
  if (
    currentStatus !== 'submitted' &&
    currentStatus !== 'pending_human_review' &&
    currentStatus !== 'failed'
  ) {
    throw new ApiClientError(
      `Claim '${claimId}' cannot be edited while its status is '${currentStatus}'.`,
      {
        status: 409,
        errorCode: 'claim_update_not_allowed',
      },
    )
  }

  const normalizedNumber = payload.claim_number.trim()
  if (
    claimsStore.some(
      (claim) =>
        claim.claim_id !== claimId && claim.claim_number === normalizedNumber,
    )
  ) {
    throw new ApiClientError(
      `Claim number '${normalizedNumber}' already exists.`,
      {
        status: 409,
        errorCode: 'duplicate_claim_number',
      },
    )
  }

  const updatedClaim: Claim = {
    ...existing,
    claim_number: normalizedNumber,
    policy_number: payload.policy_number.trim(),
    patient_reference: payload.patient_reference.trim(),
    hospital_name:
      payload.hospital_name === undefined
        ? existing.hospital_name
        : payload.hospital_name?.trim() || null,
    admission_date:
      payload.admission_date === undefined
        ? existing.admission_date
        : payload.admission_date || null,
    discharge_date:
      payload.discharge_date === undefined
        ? existing.discharge_date
        : payload.discharge_date || null,
    claimed_amount:
      payload.claimed_amount === undefined
        ? existing.claimed_amount
        : payload.claimed_amount.trim(),
    currency:
      payload.currency === undefined
        ? existing.currency
        : payload.currency.trim().toUpperCase(),
    metadata: existing.metadata,
    updated_at: nowIso(),
  }

  claimsStore = claimsStore.map((claim) =>
    claim.claim_id === claimId ? updatedClaim : claim,
  )
  const existingStatus = statusStore[claimId]
  if (existingStatus) {
    statusStore[claimId] = {
      ...existingStatus,
      claim_number: normalizedNumber,
    }
  }
  return clone(updatedClaim)
}

export async function mockListClaimDocuments(
  claimId: string,
): Promise<DocumentRecord[]> {
  await mockGetClaim(claimId)
  return clone(documentsStore[claimId] ?? [])
}

export async function mockUploadClaimDocument(
  claimId: string,
  documentType: DocumentType,
  file: File,
): Promise<DocumentUploadResponse> {
  const claim = await mockGetClaim(claimId)
  const currentStatus = statusStore[claimId]?.claim_status ?? claim.status
  if (currentStatus === 'processing') {
    throw new ApiClientError(
      `Documents cannot be uploaded while claim '${claimId}' is processing.`,
      {
        status: 409,
        errorCode: 'document_upload_not_allowed',
      },
    )
  }

  const doc: DocumentRecord = {
    document_id: createMockUuid(),
    claim_id: claimId,
    document_type: documentType,
    file_name: file.name,
    storage_bucket: 'local-temporary',
    storage_path: `${claimId}/mock_${file.name}`,
    mime_type: file.type || 'application/pdf',
    page_count: null,
    ocr_applied: false,
    extracted_payload: {},
    created_at: nowIso(),
  }

  const existing = documentsStore[claimId] ?? []
  documentsStore[claimId] = [...existing, doc]

  return {
    document: clone(doc),
    storage_mode: 'frontend_mock',
    persistence_notice:
      'Staged in frontend mock store while backend is offline. Real uploads will use backend temporary or Supabase storage.',
  }
}

export async function mockDeleteClaimDocument(
  claimId: string,
  documentId: string,
): Promise<void> {
  const claim = await mockGetClaim(claimId)
  const currentStatus = statusStore[claimId]?.claim_status ?? claim.status
  if (currentStatus !== 'submitted') {
    throw new ApiClientError(
      `Documents can only be removed while claim '${claimId}' is submitted.`,
      {
        status: 409,
        errorCode: 'document_removal_not_allowed',
      },
    )
  }

  const documents = documentsStore[claimId] ?? []
  if (!documents.some((document) => document.document_id === documentId)) {
    throw new ApiClientError(
      `Document '${documentId}' was not found for claim '${claimId}'.`,
      {
        status: 404,
        errorCode: 'document_not_found',
      },
    )
  }
  documentsStore[claimId] = documents.filter(
    (document) => document.document_id !== documentId,
  )
}

export async function mockGetClaimStatus(
  claimId: string,
): Promise<ClaimStatusResponse> {
  const claim = await mockGetClaim(claimId)
  const existing = statusStore[claimId]
  if (existing) {
    return clone(existing)
  }

  return {
    claim_id: claim.claim_id,
    claim_number: claim.claim_number,
    claim_status: claim.status,
    assessment_outcome: null,
    financial_calculation_status: null,
    agent_statuses: {},
    warnings: [],
    errors: [],
    report_available: Boolean(reportStore[claimId]),
  }
}

export async function mockGetClaimReport(
  claimId: string,
): Promise<AssessmentReport> {
  await mockGetClaim(claimId)
  const report = reportStore[claimId]
  if (!report) {
    throw new ApiClientError(
      `No assessment report is available yet for claim '${claimId}'.`,
      {
        status: 404,
        errorCode: 'assessment_report_not_found',
      },
    )
  }
  return clone(report)
}

export async function mockGetExaminerReview(
  claimId: string,
): Promise<ExaminerReviewRecord> {
  return clone(
    examinerReviewStore[claimId] ?? {
      claimId,
      notes: '',
      findingObservations: {},
      decision: null,
      status: 'pending',
      updatedAt: null,
    },
  )
}

export async function mockSaveExaminerReview(
  claimId: string,
  update: ExaminerReviewUpdate,
): Promise<ExaminerReviewRecord> {
  const previous = await mockGetExaminerReview(claimId)
  const decision =
    update.decision === undefined ? previous.decision : update.decision
  const record: ExaminerReviewRecord = {
    ...previous,
    notes: update.notes ?? previous.notes,
    findingObservations: {
      ...previous.findingObservations,
      ...update.findingObservations,
    },
    decision,
    status:
      decision === null || decision === 'pending' ? 'pending' : 'completed',
    updatedAt: new Date().toISOString(),
  }
  examinerReviewStore[claimId] = record
  return clone(record)
}

export async function mockRunClaimAssessment(
  claimId: string,
): Promise<AssessmentRunResponse> {
  const claim = await mockGetClaim(claimId)
  if (claim.status === 'processing') {
    throw new ApiClientError(
      `An assessment run is already in progress for claim '${claimId}'.`,
      {
        status: 409,
        errorCode: 'assessment_in_progress',
      },
    )
  }

  const timestamp = nowIso()
  const updatedClaim: Claim = {
    ...claim,
    status: 'pending_human_review',
    updated_at: timestamp,
  }
  claimsStore = claimsStore.map((item) =>
    item.claim_id === claimId ? updatedClaim : item,
  )

  const report: AssessmentReport = {
    report_id: createMockUuid(),
    claim_id: claim.claim_id,
    claim_number: claim.claim_number,
    requires_human_review: true,
    advisory_status: 'pending_human_review',
    assessment_outcome: 'completed',
    financial_calculation_status: 'not_calculated',
    executive_summary:
      'Frontend mock assessment completed without fabricating findings or eligible expense calculations. Human review is required.',
    agent_results: {},
    findings: [],
    claimed_amount: claim.claimed_amount,
    provisional_eligible_amount: null,
    currency: claim.currency,
    expense_breakdown: {},
    unresolved_items: [
      'Provisional eligible expense amount was not calculated (frontend mock mode).',
    ],
    warnings: [],
    errors: [],
    generated_at: timestamp,
  }

  reportStore[claimId] = report
  statusStore[claimId] = {
    claim_id: claim.claim_id,
    claim_number: claim.claim_number,
    claim_status: updatedClaim.status,
    assessment_outcome: report.assessment_outcome,
    financial_calculation_status: report.financial_calculation_status,
    agent_statuses: {},
    warnings: report.warnings,
    errors: [],
    report_available: true,
  }

  return {
    claim: clone(updatedClaim),
    report: clone(report),
    agent_statuses: {},
    warnings: clone(report.warnings),
    errors: [],
  }
}
