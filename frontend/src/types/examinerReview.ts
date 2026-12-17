export type SimulatedExaminerDecision =
  | 'pending'
  | 'approve'
  | 'reject'
  | 'request_information'
  | 'continue_review'

export interface ExaminerReviewRecord {
  claimId: string
  notes: string
  findingObservations: Record<string, string>
  decision: SimulatedExaminerDecision | null
  status: 'pending' | 'completed'
  updatedAt: string | null
}

export interface ExaminerReviewUpdate {
  notes?: string
  findingObservations?: Record<string, string>
  decision?: SimulatedExaminerDecision | null
}
