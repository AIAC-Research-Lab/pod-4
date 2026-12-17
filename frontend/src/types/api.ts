/**
 * Shared TypeScript types mirroring MediClaim AI backend Pydantic schemas
 * (`backend/app/schemas/` and `backend/app/api/schemas.py`).
 *
 * Monetary fields (`Decimal` in Python) serialize as strings to preserve exact
 * precision and must never be rounded or recalculated in client code.
 */

export type ClaimStatus =
  | 'submitted'
  | 'processing'
  | 'pending_human_review'
  | 'human_reviewed'
  | 'failed'

export type DocumentType =
  | 'hospital_bill'
  | 'discharge_summary'
  | 'prescription'
  | 'policy_document'
  | 'diagnostic_report'
  | 'other'

export type AgentName =
  | 'document_intelligence'
  | 'medical_verification'
  | 'policy_interpretation'
  | 'anomaly_detection'
  | 'expense_assessment'

export type AgentExecutionStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'completed_with_warnings'
  | 'failed'
  | 'skipped'

export type FindingSeverity = 'info' | 'low' | 'medium' | 'high' | 'critical'

export type AssessmentOutcome = 'completed' | 'partially_completed' | 'failed'

export type FinancialCalculationStatus =
  | 'calculated'
  | 'not_calculated'
  | 'failed'

export interface HealthResponse {
  status: string
  app_name: string
  environment: string
  mock_agents: boolean
  supabase_enabled: boolean
}

export interface Claim {
  claim_id: string
  claim_number: string
  policy_number: string
  patient_reference: string
  hospital_name: string | null
  admission_date: string | null
  discharge_date: string | null
  claimed_amount: string
  currency: string
  status: ClaimStatus
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface ClaimCreateRequest {
  claim_number: string
  policy_number: string
  patient_reference: string
  hospital_name?: string | null
  admission_date?: string | null
  discharge_date?: string | null
  claimed_amount?: string
  currency?: string
  metadata?: Record<string, unknown>
}

export interface ClaimListResponse {
  items: Claim[]
  total: number
}

export interface DocumentRecord {
  document_id: string
  claim_id: string
  document_type: DocumentType
  file_name: string
  storage_bucket: string
  storage_path: string
  mime_type: string
  page_count: number | null
  ocr_applied: boolean
  extracted_payload: Record<string, unknown>
  created_at: string
}

export interface DocumentUploadResponse {
  document: DocumentRecord
  storage_mode: string
  persistence_notice: string
}

export interface EvidenceReference {
  document_id: string | null
  document_name: string
  page_number: number | null
  section: string | null
  quote: string
  bounding_box: Record<string, number> | null
}

export interface Finding {
  finding_id: string
  agent_name: AgentName
  category: string
  description: string
  severity: FindingSeverity
  supporting_evidence: EvidenceReference[]
  source_document: string
  source_document_id: string | null
  page_reference: number | null
  confidence: number | null
  uncertainty_note: string | null
}

export interface AgentResult {
  agent_name: AgentName
  status: AgentExecutionStatus
  summary: string
  findings: Finding[]
  data: Record<string, unknown>
  confidence: number | null
  warnings: string[]
  errors: string[]
  executed_at: string
}

export interface AssessmentReport {
  report_id: string
  claim_id: string
  claim_number: string
  requires_human_review: true
  advisory_status: 'pending_human_review'
  assessment_outcome: AssessmentOutcome
  financial_calculation_status: FinancialCalculationStatus
  executive_summary: string
  agent_results: Partial<Record<AgentName, AgentResult>>
  findings: Finding[]
  claimed_amount: string
  provisional_eligible_amount: string | null
  currency: string
  expense_breakdown: Record<string, unknown>
  unresolved_items: string[]
  warnings: string[]
  errors: string[]
  generated_at: string
}

export interface ClaimStatusResponse {
  claim_id: string
  claim_number: string
  claim_status: ClaimStatus
  assessment_outcome: AssessmentOutcome | null
  financial_calculation_status: FinancialCalculationStatus | null
  agent_statuses: Partial<Record<AgentName, AgentResult>>
  warnings: string[]
  errors: string[]
  report_available: boolean
}

export interface AssessmentRunResponse {
  claim: Claim
  report: AssessmentReport
  agent_statuses: Partial<Record<AgentName, AgentResult>>
  warnings: string[]
  errors: string[]
}

export interface ApiErrorResponse {
  error_code: string
  detail: string
  details: unknown
  timestamp: string
}
