import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { resetMockStore } from '../api'
import type {
  AgentName,
  AgentResult,
  AssessmentReport,
  Claim,
  ClaimStatusResponse,
  DocumentRecord,
} from '../types/api'

const CLAIM_ID = '11111111-1111-4111-8111-111111111111'
const CLAIM: Claim = {
  claim_id: CLAIM_ID,
  claim_number: 'SYN-CLM-2026-001',
  policy_number: 'SYN-POL-9001',
  patient_reference: 'SYN-PAT-001',
  hospital_name: 'Synthetic General Hospital',
  admission_date: '2026-10-01',
  discharge_date: '2026-10-05',
  claimed_amount: '42500.00',
  currency: 'INR',
  status: 'pending_human_review',
  metadata: { synthetic: true },
  created_at: '2026-12-13T08:00:00Z',
  updated_at: '2026-12-13T08:00:00Z',
}

const DOCUMENT: DocumentRecord = {
  document_id: '22222222-2222-4222-8222-222222222222',
  claim_id: CLAIM_ID,
  document_type: 'hospital_bill',
  file_name: 'synthetic_bill.pdf',
  storage_bucket: 'local-temporary',
  storage_path: `${CLAIM_ID}/synthetic_bill.pdf`,
  mime_type: 'application/pdf',
  page_count: 2,
  ocr_applied: false,
  extracted_payload: { synthetic_fixture: true },
  created_at: '2026-12-13T08:05:00Z',
}

function agentResult(
  agentName: AgentName,
  status: AgentResult['status'],
): AgentResult {
  return {
    agent_name: agentName,
    status,
    summary: 'Synthetic progress fixture only.',
    findings: [],
    data: {},
    confidence: null,
    warnings: [],
    errors: [],
    executed_at: '2026-12-13T08:10:00Z',
  }
}

const STATUS: ClaimStatusResponse = {
  claim_id: CLAIM_ID,
  claim_number: CLAIM.claim_number,
  claim_status: CLAIM.status,
  assessment_outcome: 'failed',
  financial_calculation_status: 'calculated',
  agent_statuses: {
    document_intelligence: agentResult('document_intelligence', 'running'),
    policy_interpretation: {
      ...agentResult('policy_interpretation', 'completed_with_warnings'),
      warnings: ['Synthetic agent warning.'],
    },
    medical_verification: agentResult('medical_verification', 'completed'),
    anomaly_detection: {
      ...agentResult('anomaly_detection', 'failed'),
      errors: ['Synthetic agent failure explanation.'],
    },
    expense_assessment: agentResult('expense_assessment', 'pending'),
  },
  warnings: ['Synthetic status warning.'],
  errors: ['Synthetic status error.'],
  report_available: true,
}

const REPORT: AssessmentReport = {
  report_id: '33333333-3333-4333-8333-333333333333',
  claim_id: CLAIM_ID,
  claim_number: CLAIM.claim_number,
  requires_human_review: true,
  advisory_status: 'pending_human_review',
  assessment_outcome: 'failed',
  financial_calculation_status: 'calculated',
  executive_summary: 'Synthetic report fixture.',
  agent_results: {},
  findings: [
    {
      finding_id: '44444444-4444-4444-8444-444444444444',
      agent_name: 'document_intelligence',
      category: 'Synthetic document note',
      description: 'Synthetic fixture description; not medical evidence.',
      severity: 'medium',
      supporting_evidence: [],
      source_document: DOCUMENT.file_name,
      source_document_id: DOCUMENT.document_id,
      page_reference: 2,
      confidence: 0.75,
      uncertainty_note: 'Synthetic uncertainty note.',
    },
    {
      finding_id: '55555555-5555-4555-8555-555555555555',
      agent_name: 'document_intelligence',
      category: 'Synthetic informational item',
      description: 'Synthetic informational fixture.',
      severity: 'info',
      supporting_evidence: [],
      source_document: '',
      source_document_id: null,
      page_reference: null,
      confidence: null,
      uncertainty_note: null,
    },
    {
      finding_id: '66666666-6666-4666-8666-666666666666',
      agent_name: 'policy_interpretation',
      category: 'Synthetic critical-severity item',
      description: 'Synthetic critical-severity fixture.',
      severity: 'critical',
      supporting_evidence: [],
      source_document: '',
      source_document_id: null,
      page_reference: null,
      confidence: null,
      uncertainty_note: null,
    },
  ],
  claimed_amount: '42500.00',
  provisional_eligible_amount: '30000.00',
  currency: 'INR',
  expense_breakdown: {
    category_breakdown: { 'Synthetic category': '1250.00' },
    deductions: [{ reason: 'Synthetic deduction', amount: '250.00' }],
  },
  unresolved_items: ['Synthetic unresolved item.'],
  warnings: ['Synthetic warning.'],
  errors: ['Synthetic report error.'],
  generated_at: '2026-12-13T08:15:00Z',
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

function renderWorkspace() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/claims/${CLAIM_ID}`]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Claim workspace', () => {
  beforeEach(() => {
    resetMockStore()
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('renders claim, document, read-only assessment, findings, and supplied expenses', async () => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url === '/health') {
        return Promise.resolve(
          jsonResponse({
            status: 'ok',
            app_name: 'MediClaim AI',
            environment: 'development',
            mock_agents: true,
            supabase_enabled: false,
          }),
        )
      }
      if (url === `/api/v1/claims/${CLAIM_ID}`) {
        return Promise.resolve(jsonResponse(CLAIM))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/documents`) {
        return Promise.resolve(jsonResponse([DOCUMENT]))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/status`) {
        return Promise.resolve(jsonResponse(STATUS))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/report`) {
        return Promise.resolve(jsonResponse(REPORT))
      }
      return Promise.resolve(jsonResponse({ detail: 'Not found' }, 404))
    })

    renderWorkspace()

    await waitFor(() => {
      expect(screen.getAllByText('Synthetic document note')).toHaveLength(2)
    })

    expect(screen.getByText('SYN-POL-9001')).toBeInTheDocument()
    expect(screen.getByText('SYN-PAT-001')).toBeInTheDocument()
    expect(screen.getByText('Synthetic General Hospital')).toBeInTheDocument()
    expect(screen.getAllByText('synthetic_bill.pdf')).toHaveLength(3)
    expect(screen.getAllByText('Uploaded')).toHaveLength(2)
    expect(screen.getByText('Not provided')).toBeInTheDocument()

    expect(screen.getAllByText('Document Intelligence')).toHaveLength(3)
    expect(screen.getByText('Processing')).toBeInTheDocument()
    expect(screen.getAllByText('Policy Interpretation')).toHaveLength(2)
    expect(screen.getByText('Requires Attention')).toBeInTheDocument()
    expect(screen.getByText('Medical Record Verification')).toBeInTheDocument()
    expect(screen.getByText('Fraud and Anomaly Detection')).toBeInTheDocument()
    expect(screen.getByText('Expense Assessment')).toBeInTheDocument()
    expect(screen.getByText('Supervisor')).toBeInTheDocument()
    expect(screen.getAllByText('Not Started')).toHaveLength(2)
    expect(screen.getByText('Assessment failed')).toBeInTheDocument()
    expect(screen.getByText('Synthetic agent failure explanation.')).toBeInTheDocument()
    expect(screen.getByText('Synthetic agent warning.')).toBeInTheDocument()
    expect(
      screen.getByText(/does not start an assessment/i),
    ).toBeInTheDocument()

    expect(screen.getAllByText('Informational')).toHaveLength(2)
    expect(screen.getAllByText('Medium severity')).toHaveLength(2)
    expect(screen.getAllByText('Critical severity')).toHaveLength(2)
    expect(screen.queryByText('Unresolved issue')).not.toBeInTheDocument()
    expect(screen.getByText('Source:')).toBeInTheDocument()
    expect(screen.getAllByText('Page:')).toHaveLength(2)
    expect(screen.getByText('Confidence:')).toBeInTheDocument()
    expect(screen.getByText('Synthetic warning.')).toBeInTheDocument()
    expect(screen.getByText('Synthetic status warning.')).toBeInTheDocument()
    expect(screen.getByText('Synthetic status error.')).toBeInTheDocument()
    expect(screen.getByText('Synthetic report error.')).toBeInTheDocument()
    expect(screen.getAllByText('Synthetic unresolved item.')).toHaveLength(2)
    expect(screen.getByText('INR 30,000.00')).toBeInTheDocument()
    expect(screen.getByText('Synthetic category')).toBeInTheDocument()
    expect(screen.getByText('Synthetic deduction')).toBeInTheDocument()
    expect(
      fetchSpy.mock.calls.some(([, init]) => init?.method === 'POST'),
    ).toBe(false)

    expect(
      screen.getByText(/No real insurance decision is being recorded/i),
    ).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Examiner notes'), {
      target: { value: 'Synthetic examiner note.' },
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Save SIMULATED notes and observations',
      }),
    )
    await waitFor(() => {
      expect(
        screen.getByText('Simulated examiner notes saved'),
      ).toBeInTheDocument()
    })

    fireEvent.change(screen.getByLabelText('Examiner decision (SIMULATED)'), {
      target: { value: 'approve' },
    })
    fireEvent.click(
      screen.getByRole('button', { name: 'Record SIMULATED decision' }),
    )
    await waitFor(() => {
      expect(screen.getByText(/Simulated review completed/i)).toBeInTheDocument()
    })
    expect(screen.getAllByText(/Approve \(SIMULATED\)/)).toHaveLength(2)
  })

  it('shows the claim API error for a missing claim', async () => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url === '/health') {
        return Promise.resolve(
          jsonResponse({
            status: 'ok',
            app_name: 'MediClaim AI',
            environment: 'development',
            mock_agents: true,
            supabase_enabled: false,
          }),
        )
      }
      return Promise.resolve(
        jsonResponse(
          {
            error_code: 'claim_not_found',
            detail: 'Synthetic claim was not found.',
            details: null,
            timestamp: '2026-12-13T08:00:00Z',
          },
          404,
        ),
      )
    })

    renderWorkspace()

    expect(
      await screen.findByText('Synthetic claim was not found.'),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: /Back to Claims Queue/i }),
    ).toHaveAttribute('href', '/claims')
  })

  it('handles a claim with no documents or assessment report', async () => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url === '/health') {
        return Promise.resolve(
          jsonResponse({
            status: 'ok',
            app_name: 'MediClaim AI',
            environment: 'development',
            mock_agents: true,
            supabase_enabled: false,
          }),
        )
      }
      if (url === `/api/v1/claims/${CLAIM_ID}`) {
        return Promise.resolve(jsonResponse(CLAIM))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/documents`) {
        return Promise.resolve(jsonResponse([]))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/status`) {
        return Promise.resolve(
          jsonResponse({ ...STATUS, agent_statuses: {}, report_available: false }),
        )
      }
      return Promise.resolve(jsonResponse({ detail: 'Not found' }, 404))
    })

    renderWorkspace()

    expect(
      await screen.findByText(/No documents uploaded yet/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/No assessment report is available for this claim/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Not supplied \/ not calculated/i),
    ).toBeInTheDocument()
  })
})
