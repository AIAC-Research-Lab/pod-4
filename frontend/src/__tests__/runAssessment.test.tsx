import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ClaimWorkspacePage } from '../pages/ClaimWorkspacePage'
import type {
  AgentName,
  AgentResult,
  AssessmentReport,
  AssessmentRunResponse,
  Claim,
  ClaimStatusResponse,
  DocumentRecord,
} from '../types/api'

const CLAIM_ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'

const SUBMITTED_CLAIM: Claim = {
  claim_id: CLAIM_ID,
  claim_number: 'SYN-ASSESS-001',
  policy_number: 'SYN-POL-7001',
  patient_reference: 'SYN-PAT-7001',
  hospital_name: 'Synthetic Care Hospital',
  admission_date: '2026-04-01',
  discharge_date: '2026-04-03',
  claimed_amount: '5500.00',
  currency: 'INR',
  status: 'submitted',
  metadata: { synthetic: true },
  created_at: '2026-12-17T10:00:00Z',
  updated_at: '2026-12-17T10:00:00Z',
}

const DOCUMENT: DocumentRecord = {
  document_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
  claim_id: CLAIM_ID,
  document_type: 'hospital_bill',
  file_name: 'synthetic_bill.pdf',
  storage_bucket: 'local-temporary',
  storage_path: `${CLAIM_ID}/synthetic_bill.pdf`,
  mime_type: 'application/pdf',
  page_count: 1,
  ocr_applied: false,
  extracted_payload: {},
  created_at: '2026-12-17T10:01:00Z',
}

function makeAgent(agentName: AgentName, status: AgentResult['status']): AgentResult {
  return {
    agent_name: agentName,
    status,
    summary: `${agentName} completed.`,
    findings: [],
    data: {},
    confidence: 0.9,
    warnings: [],
    errors: [],
    executed_at: '2026-12-17T10:05:00Z',
  }
}

const ALL_FIVE_AGENTS: Record<AgentName, AgentResult> = {
  document_intelligence: makeAgent('document_intelligence', 'completed'),
  policy_interpretation: makeAgent('policy_interpretation', 'completed'),
  medical_verification: makeAgent('medical_verification', 'completed'),
  anomaly_detection: makeAgent('anomaly_detection', 'completed'),
  expense_assessment: makeAgent('expense_assessment', 'completed'),
}

const GENERATED_REPORT: AssessmentReport = {
  report_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
  claim_id: CLAIM_ID,
  claim_number: SUBMITTED_CLAIM.claim_number,
  requires_human_review: true,
  advisory_status: 'pending_human_review',
  assessment_outcome: 'completed',
  financial_calculation_status: 'calculated',
  executive_summary: 'Synthetic assessment completed and requires human review.',
  agent_results: ALL_FIVE_AGENTS,
  findings: [
    {
      finding_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
      agent_name: 'expense_assessment',
      category: 'provisional_expense_summary',
      description: 'Provisional eligible amount computed deterministically.',
      severity: 'info',
      supporting_evidence: [
        {
          document_id: DOCUMENT.document_id,
          document_name: DOCUMENT.file_name,
          page_number: 1,
          section: 'room_rent',
          quote: 'Room Rent 4000.00',
          bounding_box: null,
        },
      ],
      source_document: DOCUMENT.file_name,
      source_document_id: DOCUMENT.document_id,
      page_reference: 1,
      confidence: 0.95,
      uncertainty_note: null,
    },
  ],
  claimed_amount: '5500.00',
  provisional_eligible_amount: '4050.00',
  currency: 'INR',
  expense_breakdown: {
    eligible_by_category: { room_rent: '4050.00' },
  },
  unresolved_items: ['Waiting period clause requires human verification.'],
  warnings: [],
  errors: [],
  generated_at: '2026-12-17T10:05:00Z',
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

function renderWorkspace() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/claims/${CLAIM_ID}`]}>
        <Routes>
          <Route path="/claims/:claimId" element={<ClaimWorkspacePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ClaimWorkspacePage Run Assessment integration', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'false')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('triggers POST /assess for a submitted claim, prevents duplicate clicks while running, refreshes status, and displays the report', async () => {
    let assessed = false
    let assessCallCount = 0
    let resolveAssess!: (response: Response) => void

    const initialStatus: ClaimStatusResponse = {
      claim_id: CLAIM_ID,
      claim_number: SUBMITTED_CLAIM.claim_number,
      claim_status: 'submitted',
      assessment_outcome: null,
      financial_calculation_status: null,
      agent_statuses: {},
      warnings: [],
      errors: [],
      report_available: false,
    }

    const completedClaim: Claim = {
      ...SUBMITTED_CLAIM,
      status: 'pending_human_review',
    }

    const completedStatus: ClaimStatusResponse = {
      claim_id: CLAIM_ID,
      claim_number: SUBMITTED_CLAIM.claim_number,
      claim_status: 'pending_human_review',
      assessment_outcome: 'completed',
      financial_calculation_status: 'calculated',
      agent_statuses: ALL_FIVE_AGENTS,
      warnings: [],
      errors: [],
      report_available: true,
    }

    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === `/api/v1/claims/${CLAIM_ID}`) {
        return Promise.resolve(jsonResponse(assessed ? completedClaim : SUBMITTED_CLAIM))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/documents`) {
        return Promise.resolve(jsonResponse([DOCUMENT]))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/status`) {
        return Promise.resolve(jsonResponse(assessed ? completedStatus : initialStatus))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/report`) {
        return Promise.resolve(jsonResponse(GENERATED_REPORT))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/assess` && method === 'POST') {
        assessCallCount += 1
        assessed = true
        return new Promise<Response>((resolve) => {
          resolveAssess = resolve
        })
      }
      return Promise.resolve(jsonResponse({ detail: 'Not found' }, 404))
    })

    renderWorkspace()

    const runButton = await screen.findByRole('button', { name: /Run Assessment/i })
    expect(runButton).toBeEnabled()

    // Click once -> enters loading state and disables duplicate clicks
    fireEvent.click(runButton)

    const runningButton = await screen.findByRole('button', {
      name: /Running Assessment/i,
    })
    expect(runningButton).toBeDisabled()
    fireEvent.click(runningButton)
    expect(assessCallCount).toBe(1)

    const runResponse: AssessmentRunResponse = {
      claim: completedClaim,
      report: GENERATED_REPORT,
      agent_statuses: ALL_FIVE_AGENTS,
      warnings: [],
      errors: [],
    }
    resolveAssess(jsonResponse(runResponse))

    // Report, 5 agent statuses, findings, evidence, expense breakdown, unresolved items, and financial status appear
    expect(
      await screen.findByText('Synthetic assessment completed and requires human review.'),
    ).toBeInTheDocument()
    expect(screen.getAllByText('Document Intelligence').length).toBeGreaterThan(0)
    expect(screen.getByText('Policy Interpretation')).toBeInTheDocument()
    expect(screen.getByText('Medical Record Verification')).toBeInTheDocument()
    expect(screen.getByText('Fraud and Anomaly Detection')).toBeInTheDocument()
    expect(screen.getAllByText('Expense Assessment').length).toBeGreaterThan(0)
    expect(
      screen.getByText('Provisional eligible amount computed deterministically.'),
    ).toBeInTheDocument()
    expect(screen.getByText(/Room Rent 4000.00/i)).toBeInTheDocument()
    expect(
      screen.getAllByText('Waiting period clause requires human verification.')
        .length,
    ).toBeGreaterThan(0)
    expect(screen.getByText('INR 4,050.00')).toBeInTheDocument()
    expect(screen.getByText(/^calculated$/i)).toBeInTheDocument()
  })

  it('disables Run Assessment while claim status is processing and displays API error when assess fails', async () => {
    const failedClaim: Claim = { ...SUBMITTED_CLAIM, status: 'submitted' }
    const submittedStatus: ClaimStatusResponse = {
      claim_id: CLAIM_ID,
      claim_number: SUBMITTED_CLAIM.claim_number,
      claim_status: 'submitted',
      assessment_outcome: null,
      financial_calculation_status: null,
      agent_statuses: {},
      warnings: [],
      errors: [],
      report_available: false,
    }

    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === `/api/v1/claims/${CLAIM_ID}`) {
        return Promise.resolve(jsonResponse(failedClaim))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/documents`) {
        return Promise.resolve(jsonResponse([DOCUMENT]))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/status`) {
        return Promise.resolve(jsonResponse(submittedStatus))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/assess` && method === 'POST') {
        return Promise.resolve(
          jsonResponse(
            {
              error_code: 'assessment_conflict',
              detail: 'Claim is already being processed.',
              details: null,
              timestamp: '2026-12-17T10:05:00Z',
            },
            409,
          ),
        )
      }
      return Promise.resolve(jsonResponse({ detail: 'Not found' }, 404))
    })

    renderWorkspace()

    const runButton = await screen.findByRole('button', { name: /Run Assessment/i })
    fireEvent.click(runButton)

    expect(
      await screen.findByText('Unable to Run Assessment'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('Claim is already being processed.'),
    ).toBeInTheDocument()
  })

  it('prevents triggering assessment when claim is already in processing status', async () => {
    const processingClaim: Claim = { ...SUBMITTED_CLAIM, status: 'processing' }
    const processingStatus: ClaimStatusResponse = {
      claim_id: CLAIM_ID,
      claim_number: SUBMITTED_CLAIM.claim_number,
      claim_status: 'processing',
      assessment_outcome: null,
      financial_calculation_status: null,
      agent_statuses: {},
      warnings: [],
      errors: [],
      report_available: false,
    }

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url === `/api/v1/claims/${CLAIM_ID}`) {
        return Promise.resolve(jsonResponse(processingClaim))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/documents`) {
        return Promise.resolve(jsonResponse([DOCUMENT]))
      }
      if (url === `/api/v1/claims/${CLAIM_ID}/status`) {
        return Promise.resolve(jsonResponse(processingStatus))
      }
      return Promise.resolve(jsonResponse({ detail: 'Not found' }, 404))
    })

    renderWorkspace()

    const runningButton = await screen.findByRole('button', {
      name: /Running Assessment/i,
    })
    expect(runningButton).toBeDisabled()
  })
})
