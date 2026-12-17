import { describe, expect, it } from 'vitest'
import { formatMonetaryString } from '../utils/formatters'
import {
  MAX_UPLOAD_SIZE_BYTES,
  toClaimCreateRequest,
  validateClaimForm,
  validatePdfUploadFile,
  validateUploadFile,
} from '../utils/validation'

describe('formatters & validation utilities', () => {
  it('formats decimal strings without float math and never coerces null to 0.00', () => {
    expect(formatMonetaryString('42500.00', 'inr')).toBe('INR 42,500.00')
    expect(formatMonetaryString('999999999999.99', 'USD')).toBe(
      'USD 999,999,999,999.99',
    )
    expect(formatMonetaryString(null, 'INR')).toBe('Not calculated')
    expect(formatMonetaryString(undefined, 'INR')).toBe('Not calculated')
  })

  it('validates ClaimCreateRequest fields matching backend rules', () => {
    const invalid = validateClaimForm({
      claim_number: '   ',
      policy_number: 'SYN-POL-1',
      patient_reference: '',
      hospital_name: 'Synthetic Hospital',
      admission_date: '2026-10-05',
      discharge_date: '2026-10-01',
      claimed_amount: '-10.00',
      currency: 'IN1',
    })

    expect(invalid.claim_number).toBeDefined()
    expect(invalid.patient_reference).toBeDefined()
    expect(invalid.discharge_date).toMatch(/earlier/i)
    expect(invalid.claimed_amount).toBeDefined()
    expect(invalid.currency).toBeDefined()

    const validValues = {
      claim_number: ' SYN-CLM-2026-001 ',
      policy_number: ' SYN-POL-9001 ',
      patient_reference: ' SYN-PAT-001 ',
      hospital_name: '',
      admission_date: '2026-10-01',
      discharge_date: '2026-10-05',
      claimed_amount: '42500.00',
      currency: 'inr',
    }
    expect(validateClaimForm(validValues)).toEqual({})
    expect(toClaimCreateRequest(validValues)).toEqual({
      claim_number: 'SYN-CLM-2026-001',
      policy_number: 'SYN-POL-9001',
      patient_reference: 'SYN-PAT-001',
      hospital_name: null,
      admission_date: '2026-10-01',
      discharge_date: '2026-10-05',
      claimed_amount: '42500.00',
      currency: 'INR',
      metadata: { synthetic: true },
    })
  })

  it('validates upload file extension, MIME type, non-empty, and size limit', () => {
    const emptyFile = new File([], 'bill.pdf', { type: 'application/pdf' })
    expect(validateUploadFile(emptyFile)).toMatch(/empty/i)

    const badExt = new File(['hello'], 'notes.txt', { type: 'text/plain' })
    expect(validateUploadFile(badExt)).toMatch(/Unsupported file extension/i)

    const oversized = {
      name: 'huge.pdf',
      size: MAX_UPLOAD_SIZE_BYTES + 1,
      type: 'application/pdf',
    } as File
    expect(validateUploadFile(oversized)).toMatch(/maximum allowed size/i)

    const validPdf = new File(['%PDF-1.4'], 'bill.pdf', {
      type: 'application/pdf',
    })
    expect(validateUploadFile(validPdf)).toBeNull()
    expect(validatePdfUploadFile(validPdf)).toBeNull()

    const pngImage = new File(['png'], 'scan.png', { type: 'image/png' })
    expect(validatePdfUploadFile(pngImage)).toMatch(/Only PDF/i)
  })
})
