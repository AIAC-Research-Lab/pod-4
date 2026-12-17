import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AssessmentHistory } from '../components/AssessmentHistory'
import { AssessmentReportSummary } from '../components/AssessmentReportSummary'
import { EvidenceViewer } from '../components/EvidenceViewer'
import { FindingsSummary } from '../components/FindingsSummary'
import { ExaminerReviewPanel } from '../components/ExaminerReviewPanel'
import type {
  AgentResult,
  AssessmentReport,
  ClaimStatusResponse,
  DocumentRecord,
  Finding,
} from '../types/api'
import type { ExaminerReviewRecord } from '../types/examinerReview'

const CLAIM_ID = '11111111-1111-4111-8111-111111111111'
const DOCUMENT: DocumentRecord = {
  document_id: '22222222-2222-4222-8222-222222222222',
  claim_id: CLAIM_ID,
  document_type: 'hospital_bill',
  file_name: 'synthetic_evidence.pdf',
  storage_bucket: 'local-temporary',
  storage_path: `${CLAIM_ID}/synthetic_evidence.pdf`,
  mime_type: 'application/pdf',
  page_count: 2,
  ocr_applied: false,
  extracted_payload: { synthetic_fixture: true },
  created_at: '2026-12-13T08:05:00Z',
}

const EVIDENCE_FINDING: Finding = {
  finding_id: '33333333-3333-4333-8333-333333333333',
  agent_name: 'document_intelligence',
  category: 'Synthetic finding',
  description: 'Synthetic fixture description.',
  severity: 'medium',
  supporting_evidence: [
    {
      document_id: DOCUMENT.document_id,
      document_name: DOCUMENT.file_name,
      page_number: 2,
      section: 'Supplied section',
      quote: 'Supplied excerpt only.',
      bounding_box: null,
    },
  ],
  source_document: DOCUMENT.file_name,
  source_document_id: DOCUMENT.document_id,
  page_reference: 2,
  confidence: null,
  uncertainty_note: 'Synthetic uncertainty note.',
}

const REPORT: AssessmentReport = {
  report_id: '44444444-4444-4444-8444-444444444444',
  claim_id: CLAIM_ID,
  claim_number: 'SYN-CLM-2026-001',
  requires_human_review: true,
  advisory_status: 'pending_human_review',
  assessment_outcome: 'partially_completed',
  financial_calculation_status: 'not_calculated',
  executive_summary: 'Synthetic report summary.',
  agent_results: {},
  findings: [EVIDENCE_FINDING],
  claimed_amount: '42500.00',
  provisional_eligible_amount: null,
  currency: 'INR',
  expense_breakdown: {},
  unresolved_items: ['Synthetic unresolved item.'],
  warnings: ['Synthetic warning.'],
  errors: ['Synthetic assessment error.'],
  generated_at: '2026-12-13T08:10:00Z',
}

function agentResult(): AgentResult {
  return {
    agent_name: 'document_intelligence',
    status: 'completed_with_warnings',
    summary: 'Synthetic agent result.',
    findings: [],
    data: {
      missing_documents: ['Synthetic missing document detail.'],
      missing_information: ['Synthetic missing information detail.'],
      limitations: ['Synthetic limitation detail.'],
    },
    confidence: null,
    warnings: [],
    errors: [],
    executed_at: '2026-12-13T08:05:00Z',
  }
}

const STATUS: ClaimStatusResponse = {
  claim_id: CLAIM_ID,
  claim_number: 'SYN-CLM-2026-001',
  claim_status: 'pending_human_review',
  assessment_outcome: 'partially_completed',
  financial_calculation_status: 'not_calculated',
  agent_statuses: { document_intelligence: agentResult() },
  warnings: [],
  errors: [],
  report_available: true,
}

const REVIEW: ExaminerReviewRecord = {
  claimId: CLAIM_ID,
  notes: '',
  findingObservations: {},
  decision: null,
  status: 'pending',
  updatedAt: null,
}

describe('Phase 3 assessment report and review components', () => {
  it('renders only supplied summary, missing-information, limitation, and uncertainty data', () => {
    render(<AssessmentReportSummary report={REPORT} status={STATUS} />)

    expect(screen.getByText('Synthetic report summary.')).toBeInTheDocument()
    expect(
      screen.getByText('Synthetic missing document detail.'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('Synthetic missing information detail.'),
    ).toBeInTheDocument()
    expect(screen.getByText('Synthetic unresolved item.')).toBeInTheDocument()
    expect(screen.getByText('Synthetic limitation detail.')).toBeInTheDocument()
    expect(screen.getByText('Synthetic uncertainty note.')).toBeInTheDocument()

    render(<AssessmentReportSummary />)
    expect(
      screen.getByText(/No consolidated assessment report is available/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/No missing-document details were supplied/i),
    ).toBeInTheDocument()
  })

  it('shows supplied evidence references and links only matching session previews', () => {
    const { rerender } = render(
      <EvidenceViewer
        documents={[DOCUMENT]}
        report={REPORT}
        sessionPreviewUrls={{}}
      />,
    )

    expect(screen.getByText('synthetic_evidence.pdf')).toBeInTheDocument()
    expect(screen.getByText('Supplied excerpt only.')).toBeInTheDocument()
    expect(screen.getByText('Supplied section')).toBeInTheDocument()
    expect(screen.getByText('Preview unavailable')).toBeInTheDocument()
    expect(screen.getByText('(excerpt below)')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Open session preview/i })).toBeNull()

    rerender(
      <EvidenceViewer
        documents={[DOCUMENT]}
        report={REPORT}
        sessionPreviewUrls={{
          [DOCUMENT.document_id]: 'blob:session-preview',
        }}
      />,
    )
    expect(
      screen.getByRole('link', { name: /Open session preview/i }),
    ).toHaveAttribute('href', 'blob:session-preview')
  })

  it('does not fill absent evidence names, pages, or excerpts', () => {
    const findingWithoutEvidence: Finding = {
      ...EVIDENCE_FINDING,
      source_document: '',
      source_document_id: null,
      page_reference: null,
      supporting_evidence: [
        {
          document_id: null,
          document_name: '',
          page_number: null,
          section: null,
          quote: '',
          bounding_box: null,
        },
      ],
    }

    render(
      <EvidenceViewer
        documents={[]}
        report={{ ...REPORT, findings: [findingWithoutEvidence] }}
        sessionPreviewUrls={{}}
      />,
    )

    expect(screen.getByText('Document name not supplied')).toBeInTheDocument()
    expect(screen.getByText('Not supplied')).toBeInTheDocument()
    expect(screen.queryByText('Supplied excerpt')).toBeNull()
    expect(screen.getByText('Preview unavailable')).toBeInTheDocument()
  })

  it('groups findings by supplied severity and separates warnings and unresolved items', () => {
    const informational: Finding = {
      ...EVIDENCE_FINDING,
      finding_id: '55555555-5555-4555-8555-555555555555',
      category: 'Synthetic information',
      severity: 'info',
    }
    const critical: Finding = {
      ...EVIDENCE_FINDING,
      finding_id: '66666666-6666-4666-8666-666666666666',
      category: 'Synthetic critical item',
      severity: 'critical',
    }

    render(
      <FindingsSummary
        report={{
          ...REPORT,
          findings: [informational, EVIDENCE_FINDING, critical],
        }}
      />,
    )

    expect(
      screen.getByRole('region', { name: 'Informational findings' }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('region', { name: 'Medium severity findings' }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('region', { name: 'Critical severity findings' }),
    ).toBeInTheDocument()
    expect(screen.getByText('Warnings')).toBeInTheDocument()
    expect(screen.getByText('Assessment errors')).toBeInTheDocument()
    expect(screen.getByText('Unresolved issues')).toBeInTheDocument()
    expect(screen.getAllByText('AI-generated finding')).toHaveLength(3)
  })

  it('hides only known MOCK_MODE diagnostics and retains meaningful errors', () => {
    render(
      <FindingsSummary
        report={{
          ...REPORT,
          warnings: [
            'MOCK_MODE: Frontend mock fixture active while backend is offline.',
            'Supplied assessment warning.',
          ],
          errors: [
            'MOCK_MODE: Document Intelligence could not parse a supplied file.',
          ],
        }}
      />,
    )

    expect(
      screen.queryByText(
        'MOCK_MODE: Frontend mock fixture active while backend is offline.',
      ),
    ).toBeNull()
    expect(screen.getByText('Supplied assessment warning.')).toBeInTheDocument()
    expect(
      screen.getByText('Document Intelligence could not parse a supplied file.'),
    ).toBeInTheDocument()
  })

  it('shows supplied assessment timestamps only and an empty state without events', () => {
    const { rerender, container } = render(<AssessmentHistory />)
    expect(
      screen.getByText(/No assessment history events were supplied/i),
    ).toBeInTheDocument()
    expect(container.querySelectorAll('time')).toHaveLength(0)

    rerender(
      <AssessmentHistory
        report={REPORT}
        status={STATUS}
        review={{
          ...REVIEW,
          notes: 'Synthetic note.',
          updatedAt: '2026-12-13T08:15:00Z',
        }}
      />,
    )
    expect(container.querySelectorAll('time')).toHaveLength(3)
    expect(
      screen.getByText('Simulated examiner notes saved'),
    ).toBeInTheDocument()
    expect(screen.queryByText(/Supervisor result/i)).toBeNull()

    rerender(
      <AssessmentHistory
        review={{
          ...REVIEW,
          decision: 'pending',
          status: 'pending',
          updatedAt: '2026-12-13T08:15:00Z',
        }}
      />,
    )
    expect(screen.getByText('Simulated review kept pending')).toBeInTheDocument()
  })

  it('keeps examiner observations separate and labels all decision actions simulated', () => {
    const onSave = vi.fn()
    render(
      <ExaminerReviewPanel
        findings={[EVIDENCE_FINDING]}
        review={REVIEW}
        isLoading={false}
        isSaving={false}
        onSave={onSave}
      />,
    )

    expect(
      screen.getByText(/No real insurance decision is being recorded/i),
    ).toBeInTheDocument()
    expect(
      screen.getByLabelText(
        /Examiner observation \(separate from AI-generated finding\)/i,
      ),
    ).toBeInTheDocument()
    expect(screen.getByText(/Approve \(SIMULATED\)/)).toBeInTheDocument()
    expect(screen.getByText(/Reject \(SIMULATED\)/)).toBeInTheDocument()
    expect(
      screen.getByText(/Keep Pending Review \(SIMULATED\)/),
    ).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Examiner notes'), {
      target: { value: 'Synthetic note.' },
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Save SIMULATED notes and observations',
      }),
    )
    expect(onSave).toHaveBeenCalledWith({
      notes: 'Synthetic note.',
      findingObservations: {},
    })
  })
})
