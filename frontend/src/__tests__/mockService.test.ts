import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  fetchHealth,
  deleteClaimDocument,
  getClaim,
  getClaimReport,
  getClaimStatus,
  listClaimDocuments,
  isMockApiEnabled,
  listClaims,
  mockGetExaminerReview,
  mockSaveExaminerReview,
  resetMockStore,
  updateClaim,
  uploadClaimDocument,
} from '../api'
import { MOCK_CLAIMS, MOCK_DOCUMENTS_BY_CLAIM } from '../api/mockData'

describe('Mock API service layer', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'true')
    resetMockStore()
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('toggles cleanly via VITE_USE_MOCK_API', () => {
    expect(isMockApiEnabled()).toBe(true)
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
    expect(isMockApiEnabled()).toBe(false)
  })

  it('does not send unsupported claim updates or document deletions to a backend', () => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
    const fetchSpy = vi.spyOn(globalThis, 'fetch')

    expect(() =>
      updateClaim(MOCK_CLAIMS[0].claim_id, {
        claim_number: MOCK_CLAIMS[0].claim_number,
        policy_number: MOCK_CLAIMS[0].policy_number,
        patient_reference: MOCK_CLAIMS[0].patient_reference,
      }),
    ).toThrow(/no claim-update API is configured/i)
    expect(() =>
      deleteClaimDocument(
        MOCK_CLAIMS[0].claim_id,
        MOCK_DOCUMENTS_BY_CLAIM[MOCK_CLAIMS[0].claim_id][0].document_id,
      ),
    ).toThrow(/no document-delete API is configured/i)
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('returns synthetic health and claims without calling fetch', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')

    const health = await fetchHealth()
    expect(health.status).toBe('ok')
    expect(health.mock_agents).toBe(true)

    const claimsResponse = await listClaims()
    expect(claimsResponse.total).toBe(MOCK_CLAIMS.length)
    expect(claimsResponse.items).toHaveLength(MOCK_CLAIMS.length)
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('returns 404 ApiClientError for unknown claim IDs', async () => {
    await expect(getClaim('non-existent-id')).rejects.toMatchObject({
      name: 'ApiClientError',
      status: 404,
      errorCode: 'claim_not_found',
    })
  })

  it('stores simulated examiner review separately and clears it on reset', async () => {
    const claimId = MOCK_CLAIMS[0].claim_id
    const claimBefore = await getClaim(claimId)
    const statusBefore = await getClaimStatus(claimId)
    const reportBefore = await getClaimReport(claimId)

    const initialReview = await mockGetExaminerReview(claimId)
    expect(initialReview).toMatchObject({
      notes: '',
      findingObservations: {},
      decision: null,
      status: 'pending',
      updatedAt: null,
    })

    await mockSaveExaminerReview(claimId, {
      notes: 'Synthetic examiner note.',
      findingObservations: { 'synthetic-finding': 'Synthetic observation.' },
    })
    const pendingReview = await mockSaveExaminerReview(claimId, {
      decision: 'pending',
    })
    expect(pendingReview).toMatchObject({
      decision: 'pending',
      status: 'pending',
    })
    const completedReview = await mockSaveExaminerReview(claimId, {
      decision: 'reject',
    })

    expect(completedReview).toMatchObject({
      notes: 'Synthetic examiner note.',
      findingObservations: { 'synthetic-finding': 'Synthetic observation.' },
      decision: 'reject',
      status: 'completed',
    })
    expect(completedReview.updatedAt).toBeTruthy()
    expect(await getClaim(claimId)).toEqual(claimBefore)
    expect(await getClaimStatus(claimId)).toEqual(statusBefore)
    expect(await getClaimReport(claimId)).toEqual(reportBefore)

    resetMockStore()
    await expect(mockGetExaminerReview(claimId)).resolves.toMatchObject({
      notes: '',
      findingObservations: {},
      decision: null,
      status: 'pending',
      updatedAt: null,
    })
  })

  it('updates the existing mock claim by ID without replacing its metadata or documents', async () => {
    const claim = MOCK_CLAIMS[0]
    const documentsBefore = await listClaimDocuments(claim.claim_id)
    const claimsBefore = await listClaims()

    const updated = await updateClaim(claim.claim_id, {
      claim_number: 'SYN-CLM-2026-101-EDITED',
      policy_number: 'SYN-POL-9001-UPDATED',
      patient_reference: claim.patient_reference,
      hospital_name: claim.hospital_name,
      admission_date: claim.admission_date,
      discharge_date: claim.discharge_date,
      claimed_amount: claim.claimed_amount,
      currency: claim.currency,
      metadata: { synthetic: true },
    })

    expect(updated.claim_id).toBe(claim.claim_id)
    expect(updated.claim_number).toBe('SYN-CLM-2026-101-EDITED')
    expect(updated.policy_number).toBe('SYN-POL-9001-UPDATED')
    expect(updated.status).toBe(claim.status)
    expect(updated.created_at).toBe(claim.created_at)
    expect(updated.metadata).toEqual(claim.metadata)
    expect(await listClaimDocuments(claim.claim_id)).toEqual(documentsBefore)
    expect((await listClaims()).total).toBe(claimsBefore.total)
    expect(await getClaimStatus(claim.claim_id)).toMatchObject({
      claim_number: 'SYN-CLM-2026-101-EDITED',
      claim_status: claim.status,
    })
  })

  it('rejects duplicate claim numbers and disallowed mock claim statuses', async () => {
    await expect(
      updateClaim(MOCK_CLAIMS[1].claim_id, {
        claim_number: MOCK_CLAIMS[0].claim_number,
        policy_number: MOCK_CLAIMS[1].policy_number,
        patient_reference: MOCK_CLAIMS[1].patient_reference,
      }),
    ).rejects.toMatchObject({
      status: 409,
      errorCode: 'duplicate_claim_number',
    })

    await expect(
      updateClaim(MOCK_CLAIMS[2].claim_id, {
        claim_number: MOCK_CLAIMS[2].claim_number,
        policy_number: MOCK_CLAIMS[2].policy_number,
        patient_reference: MOCK_CLAIMS[2].patient_reference,
      }),
    ).rejects.toMatchObject({
      status: 409,
      errorCode: 'claim_update_not_allowed',
    })
    await expect(
      updateClaim(MOCK_CLAIMS[3].claim_id, {
        claim_number: MOCK_CLAIMS[3].claim_number,
        policy_number: MOCK_CLAIMS[3].policy_number,
        patient_reference: MOCK_CLAIMS[3].patient_reference,
      }),
    ).rejects.toMatchObject({
      status: 409,
      errorCode: 'claim_update_not_allowed',
    })
  })

  it('removes only permitted uploaded mock documents and preserves other records', async () => {
    const submittedClaimId = MOCK_CLAIMS[1].claim_id
    const submittedDocumentId =
      MOCK_DOCUMENTS_BY_CLAIM[submittedClaimId][0].document_id
    await deleteClaimDocument(submittedClaimId, submittedDocumentId)
    await expect(listClaimDocuments(submittedClaimId)).resolves.toEqual([])

    const reviewedClaimId = MOCK_CLAIMS[0].claim_id
    const reviewedDocumentId =
      MOCK_DOCUMENTS_BY_CLAIM[reviewedClaimId][0].document_id
    await expect(
      deleteClaimDocument(reviewedClaimId, reviewedDocumentId),
    ).rejects.toMatchObject({
      status: 409,
      errorCode: 'document_removal_not_allowed',
    })
    await expect(listClaimDocuments(reviewedClaimId)).resolves.toHaveLength(3)
  })

  it('appends new evidence without replacing documents or triggering reassessment', async () => {
    const claimId = MOCK_CLAIMS[0].claim_id
    const documentsBefore = await listClaimDocuments(claimId)
    const statusBefore = await getClaimStatus(claimId)
    const reportBefore = await getClaimReport(claimId)
    const file = new File(['%PDF-1.4 synthetic'], 'additional.pdf', {
      type: 'application/pdf',
    })

    await uploadClaimDocument(claimId, 'other', file)

    const documentsAfter = await listClaimDocuments(claimId)
    expect(documentsAfter).toHaveLength(documentsBefore.length + 1)
    expect(
      documentsAfter.map((document) => document.document_id),
    ).toEqual([
      ...documentsBefore.map((document) => document.document_id),
      expect.any(String),
    ])
    expect(await getClaimStatus(claimId)).toEqual(statusBefore)
    expect(await getClaimReport(claimId)).toEqual(reportBefore)
  })
})
