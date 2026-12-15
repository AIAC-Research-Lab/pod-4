import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ApiClientError,
  fetchHealth,
  listClaims,
  uploadClaimDocument,
} from '../api'

describe('API client layer', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('fetches health status from /health', async () => {
    const mockPayload = {
      status: 'ok',
      app_name: 'MediClaim AI',
      environment: 'development',
      mock_agents: true,
      supabase_enabled: false,
    }

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify(mockPayload), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    )

    const result = await fetchHealth()
    expect(result).toEqual(mockPayload)
    expect(fetchSpy).toHaveBeenCalledWith(
      '/health',
      expect.objectContaining({ method: 'GET' }),
    )
  })

  it('parses FastAPI ErrorResponse envelopes into ApiClientError', async () => {
    const errorEnvelope = {
      error_code: 'claim_not_found',
      detail: "Claim '123' was not found.",
      details: null,
      timestamp: '2026-12-13T08:00:00Z',
    }

    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify(errorEnvelope), {
        status: 404,
        headers: { 'content-type': 'application/json' },
      }),
    )

    await expect(listClaims()).rejects.toMatchObject({
      name: 'ApiClientError',
      status: 404,
      errorCode: 'claim_not_found',
      message: "Claim '123' was not found.",
    } satisfies Partial<ApiClientError>)
  })

  it('sends FormData without overriding multipart Content-Type on upload', async () => {
    const uploadResponse = {
      document: {
        document_id: 'doc-1',
        claim_id: 'claim-1',
        document_type: 'hospital_bill',
        file_name: 'synthetic_bill.pdf',
        storage_bucket: 'local-temporary',
        storage_path: 'claim-1/synthetic_bill.pdf',
        mime_type: 'application/pdf',
        page_count: null,
        ocr_applied: false,
        extracted_payload: {},
        created_at: '2026-12-13T08:00:00Z',
      },
      storage_mode: 'local_temporary',
      persistence_notice: 'Local temporary storage notice',
    }

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify(uploadResponse), {
        status: 201,
        headers: { 'content-type': 'application/json' },
      }),
    )

    const file = new File(['%PDF-1.4 synthetic'], 'synthetic_bill.pdf', {
      type: 'application/pdf',
    })
    const result = await uploadClaimDocument('claim-1', 'hospital_bill', file)

    expect(result.document.file_name).toBe('synthetic_bill.pdf')
    const [, requestInit] = fetchSpy.mock.calls[0]
    expect(requestInit?.body).toBeInstanceOf(FormData)
    const headers = requestInit?.headers as Headers
    expect(headers.has('Content-Type')).toBe(false)
  })
})
