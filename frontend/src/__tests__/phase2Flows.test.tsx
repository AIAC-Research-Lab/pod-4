import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { resetMockStore } from '../api'
import type { Claim, DocumentRecord } from '../types/api'

const SAMPLE_CLAIM: Claim = {
  claim_id: '11111111-1111-4111-8111-111111111111',
  claim_number: 'SYN-CLM-2026-001',
  policy_number: 'SYN-POL-9001',
  patient_reference: 'SYN-PAT-001',
  hospital_name: 'Synthetic General Hospital',
  admission_date: '2026-10-01',
  discharge_date: '2026-10-05',
  claimed_amount: '42500.00',
  currency: 'INR',
  status: 'submitted',
  metadata: { synthetic: true },
  created_at: '2026-12-13T08:00:00Z',
  updated_at: '2026-12-13T08:00:00Z',
}

function renderRoutes(initialEntries: string[]) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={initialEntries}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

describe('Phase 2 claim intake and document staging flows', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('lists and filters claims on DashboardPage', async () => {
    const secondClaim: Claim = {
      ...SAMPLE_CLAIM,
      claim_id: '22222222-2222-4222-8222-222222222222',
      claim_number: 'SYN-CLM-2026-002',
      hospital_name: 'Metro Care Synthetic Clinic',
      status: 'pending_human_review',
    }

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url === '/health') {
        return jsonResponse({
          status: 'ok',
          app_name: 'MediClaim AI',
          environment: 'development',
          mock_agents: true,
          supabase_enabled: false,
        })
      }
      if (url === '/api/v1/claims') {
        return jsonResponse({ items: [SAMPLE_CLAIM, secondClaim], total: 2 })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    renderRoutes(['/'])

    const queue = screen.getByLabelText('Claims queue')
    await waitFor(() => {
      expect(within(queue).getByText('SYN-CLM-2026-001')).toBeInTheDocument()
      expect(within(queue).getByText('SYN-CLM-2026-002')).toBeInTheDocument()
    })
    expect(within(queue).getAllByText('INR 42,500.00')).toHaveLength(2)

    fireEvent.click(
      within(queue).getByRole('tab', { name: /Pending Human Review/i }),
    )
    expect(within(queue).queryByText('SYN-CLM-2026-001')).not.toBeInTheDocument()
    expect(within(queue).getByText('SYN-CLM-2026-002')).toBeInTheDocument()
  })

  it('creates a synthetic claim on NewClaimPage and navigates to workspace', async () => {
    const docs: DocumentRecord[] = []

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/health') {
        return jsonResponse({
          status: 'ok',
          app_name: 'MediClaim AI',
          environment: 'development',
          mock_agents: true,
          supabase_enabled: false,
        })
      }
      if (url === '/api/v1/claims' && method === 'POST') {
        return jsonResponse(SAMPLE_CLAIM, 201)
      }
      if (url === `/api/v1/claims/${SAMPLE_CLAIM.claim_id}`) {
        return jsonResponse(SAMPLE_CLAIM)
      }
      if (url === `/api/v1/claims/${SAMPLE_CLAIM.claim_id}/documents`) {
        return jsonResponse(docs)
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    renderRoutes(['/claims/new'])

    fireEvent.click(
      screen.getByRole('button', { name: /Fill Synthetic Example/i }),
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: /Create Claim & Open Workspace/i,
      }),
    )

    await waitFor(() => {
      expect(
        screen.getByText(/Upload Synthetic Claim Documents/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('SYN-CLM-2026-001')).toBeInTheDocument()
  })

  it('uploads a synthetic PDF document inside ClaimWorkspacePage', async () => {
    const uploadedDoc: DocumentRecord = {
      document_id: '33333333-3333-4333-8333-333333333333',
      claim_id: SAMPLE_CLAIM.claim_id,
      document_type: 'hospital_bill',
      file_name: 'synthetic_bill.pdf',
      storage_bucket: 'local-temporary',
      storage_path: `${SAMPLE_CLAIM.claim_id}/abc_synthetic_bill.pdf`,
      mime_type: 'application/pdf',
      page_count: null,
      ocr_applied: false,
      extracted_payload: {},
      created_at: '2026-12-13T08:05:00Z',
    }
    const docs: DocumentRecord[] = []

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/health') {
        return jsonResponse({
          status: 'ok',
          app_name: 'MediClaim AI',
          environment: 'development',
          mock_agents: true,
          supabase_enabled: false,
        })
      }
      if (url === `/api/v1/claims/${SAMPLE_CLAIM.claim_id}`) {
        return jsonResponse(SAMPLE_CLAIM)
      }
      if (
        url === `/api/v1/claims/${SAMPLE_CLAIM.claim_id}/documents` &&
        method === 'GET'
      ) {
        return jsonResponse(docs)
      }
      if (
        url === `/api/v1/claims/${SAMPLE_CLAIM.claim_id}/documents` &&
        method === 'POST'
      ) {
        docs.push(uploadedDoc)
        return jsonResponse(
          {
            document: uploadedDoc,
            storage_mode: 'local_temporary',
            persistence_notice:
              'Stored in temporary local development storage outside frontend/.',
          },
          201,
        )
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    renderRoutes([`/claims/${SAMPLE_CLAIM.claim_id}`])

    await waitFor(() => {
      expect(screen.getByText(/No documents uploaded yet/i)).toBeInTheDocument()
    })

    const fileInput = screen.getByLabelText(/Add PDF File/i)
    const pdfFile = new File(['%PDF-1.4 synthetic'], 'synthetic_bill.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(fileInput, { target: { files: [pdfFile] } })

    fireEvent.click(screen.getByRole('button', { name: /Upload Document/i }))

    await waitFor(() => {
      expect(
        screen.getByText(/Stored in temporary local development storage/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('Registered Documents (1)')).toBeInTheDocument()
    expect(screen.getByText('synthetic_bill.pdf')).toBeInTheDocument()
  })

  it('creates a claim with staged PDFs, removes one before submit, and persists remaining PDF in mock mode', async () => {
    vi.stubEnv('VITE_USE_MOCK_API', 'true')
    resetMockStore()

    renderRoutes(['/claims/new'])

    fireEvent.change(screen.getByLabelText(/Claim Number/i), {
      target: { value: 'SYN-CLM-2026-777' },
    })
    fireEvent.change(screen.getByLabelText(/Policy Number/i), {
      target: { value: 'SYN-POL-7777' },
    })
    fireEvent.change(screen.getByLabelText(/Patient Reference/i), {
      target: { value: 'SYN-PAT-777' },
    })
    fireEvent.change(screen.getByLabelText(/Claimed Amount/i), {
      target: { value: '19500.00' },
    })

    const fileInput = screen.getByLabelText(/Add PDF File/i)
    const billPdf = new File(['%PDF-1.4 bill'], 'bill_keep.pdf', {
      type: 'application/pdf',
    })
    const extraPdf = new File(['%PDF-1.4 extra'], 'extra_remove.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(fileInput, { target: { files: [billPdf, extraPdf] } })

    fireEvent.click(
      screen.getByRole('button', { name: 'Remove extra_remove.pdf' }),
    )

    fireEvent.click(
      screen.getByRole('button', { name: /Create Claim & Upload 1 PDF/i }),
    )

    await waitFor(() => {
      expect(screen.getByText('SYN-CLM-2026-777')).toBeInTheDocument()
      expect(screen.getByText('Registered Documents (1)')).toBeInTheDocument()
    })
    expect(screen.getByText('bill_keep.pdf')).toBeInTheDocument()
    expect(screen.queryByText('extra_remove.pdf')).not.toBeInTheDocument()
  })
})
