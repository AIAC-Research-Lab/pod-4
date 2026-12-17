import { describe, expect, it } from 'vitest'
import { getClaimWorkflowPolicy } from '../utils/claimWorkflow'

describe('Claim workflow availability', () => {
  it('allows mock edits and document changes for submitted claims but not decisions', () => {
    const policy = getClaimWorkflowPolicy('submitted', true)

    expect(policy.canEditClaim).toBe(true)
    expect(policy.canRecordSimulatedDecision).toBe(false)
    expect(policy.canUploadDocuments).toBe(true)
    expect(policy.canRemoveUploadedDocuments).toBe(true)
    expect(policy.decisionUnavailableReason).toMatch(/pending human review/i)
  })

  it('keeps processing claims read-only with explicit action explanations', () => {
    const policy = getClaimWorkflowPolicy('processing', true)

    expect(policy.canEditClaim).toBe(false)
    expect(policy.canRecordSimulatedDecision).toBe(false)
    expect(policy.canUploadDocuments).toBe(false)
    expect(policy.canRemoveUploadedDocuments).toBe(false)
    expect(policy.editUnavailableReason).toMatch(/processing/i)
    expect(policy.uploadUnavailableReason).toMatch(/processing/i)
  })

  it('permits review decisions only for pending human review claims', () => {
    const policy = getClaimWorkflowPolicy('pending_human_review', true)

    expect(policy.canEditClaim).toBe(true)
    expect(policy.canRecordSimulatedDecision).toBe(true)
    expect(policy.canUploadDocuments).toBe(true)
    expect(policy.canRemoveUploadedDocuments).toBe(false)
    expect(policy.statusMessage).toMatch(/no reassessment starts automatically/i)
  })

  it('keeps human-reviewed claims from being edited or decided again', () => {
    const policy = getClaimWorkflowPolicy('human_reviewed', true)

    expect(policy.canEditClaim).toBe(false)
    expect(policy.canRecordSimulatedDecision).toBe(false)
    expect(policy.canUploadDocuments).toBe(true)
    expect(policy.canRemoveUploadedDocuments).toBe(false)
    expect(policy.editUnavailableReason).toMatch(/no reopen workflow/i)
  })

  it('allows failed-claim correction in mock mode without clearing failure or deciding', () => {
    const policy = getClaimWorkflowPolicy('failed', true)

    expect(policy.canEditClaim).toBe(true)
    expect(policy.canRecordSimulatedDecision).toBe(false)
    expect(policy.canUploadDocuments).toBe(true)
    expect(policy.statusMessage).toMatch(/do not clear the failure/i)
  })

  it('never exposes claim editing or uploaded-document removal outside mock mode', () => {
    const policy = getClaimWorkflowPolicy('pending_human_review', false)

    expect(policy.canEditClaim).toBe(false)
    expect(policy.canRecordSimulatedDecision).toBe(true)
    expect(policy.canRemoveUploadedDocuments).toBe(false)
    expect(policy.editUnavailableReason).toMatch(/no claim-update API/i)
    expect(policy.removalUnavailableReason).toMatch(/no document-delete API/i)
  })
})
