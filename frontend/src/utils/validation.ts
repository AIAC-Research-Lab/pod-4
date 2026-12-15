import type { ClaimCreateRequest } from '../types/api'

export const ALLOWED_PDF_EXTENSIONS = ['.pdf'] as const
export const ALLOWED_PDF_MIME_TYPES = ['application/pdf'] as const
export const ALLOWED_UPLOAD_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg'] as const
export const ALLOWED_UPLOAD_MIME_TYPES = [
  'application/pdf',
  'image/png',
  'image/jpeg',
] as const
export const MAX_UPLOAD_SIZE_MB = 25
export const MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024

export interface ClaimFormValues {
  claim_number: string
  policy_number: string
  patient_reference: string
  hospital_name: string
  admission_date: string
  discharge_date: string
  claimed_amount: string
  currency: string
}

export type ClaimFormErrors = Partial<Record<keyof ClaimFormValues, string>>

export function validateClaimForm(values: ClaimFormValues): ClaimFormErrors {
  const errors: ClaimFormErrors = {}

  if (!values.claim_number.trim()) {
    errors.claim_number = 'Claim number is required.'
  } else if (values.claim_number.trim().length > 100) {
    errors.claim_number = 'Claim number must be 100 characters or fewer.'
  }

  if (!values.policy_number.trim()) {
    errors.policy_number = 'Policy number is required.'
  } else if (values.policy_number.trim().length > 100) {
    errors.policy_number = 'Policy number must be 100 characters or fewer.'
  }

  if (!values.patient_reference.trim()) {
    errors.patient_reference =
      'Synthetic or anonymized patient reference is required.'
  } else if (values.patient_reference.trim().length > 100) {
    errors.patient_reference = 'Patient reference must be 100 characters or fewer.'
  }

  if (values.hospital_name.trim().length > 255) {
    errors.hospital_name = 'Hospital name must be 255 characters or fewer.'
  }

  if (
    values.admission_date &&
    values.discharge_date &&
    values.discharge_date < values.admission_date
  ) {
    errors.discharge_date =
      'Discharge date cannot be earlier than admission date.'
  }

  const amount = values.claimed_amount.trim()
  if (!amount) {
    errors.claimed_amount = 'Claimed amount is required (e.g. 42500.00).'
  } else if (!/^\d+(?:\.\d{1,2})?$/.test(amount)) {
    errors.claimed_amount =
      'Enter a non-negative decimal amount with up to 2 decimal places.'
  }

  const currency = values.currency.trim().toUpperCase()
  if (!/^[A-Z]{3}$/.test(currency)) {
    errors.currency = 'Currency must be a 3-letter ISO alphabetic code (e.g. INR).'
  }

  return errors
}

export function toClaimCreateRequest(values: ClaimFormValues): ClaimCreateRequest {
  return {
    claim_number: values.claim_number.trim(),
    policy_number: values.policy_number.trim(),
    patient_reference: values.patient_reference.trim(),
    hospital_name: values.hospital_name.trim() || null,
    admission_date: values.admission_date || null,
    discharge_date: values.discharge_date || null,
    claimed_amount: values.claimed_amount.trim() || '0.00',
    currency: values.currency.trim().toUpperCase(),
    metadata: { synthetic: true },
  }
}

export function validateUploadFile(file: File | null | undefined): string | null {
  if (!file) {
    return 'Select a PDF, PNG, or JPG file to upload.'
  }

  if (file.size === 0) {
    return 'Selected file is empty (0 bytes).'
  }

  if (file.size > MAX_UPLOAD_SIZE_BYTES) {
    return `File exceeds the maximum allowed size of ${MAX_UPLOAD_SIZE_MB} MB.`
  }

  const lowerName = file.name.toLowerCase()
  const hasValidExt = ALLOWED_UPLOAD_EXTENSIONS.some((ext) =>
    lowerName.endsWith(ext),
  )
  if (!hasValidExt) {
    return `Unsupported file extension. Allowed: ${ALLOWED_UPLOAD_EXTENSIONS.join(', ')}.`
  }

  if (
    file.type &&
    !ALLOWED_UPLOAD_MIME_TYPES.includes(
      file.type.toLowerCase() as (typeof ALLOWED_UPLOAD_MIME_TYPES)[number],
    )
  ) {
    return `Unsupported MIME type '${file.type}'. Allowed: PDF, PNG, JPEG.`
  }

  return null
}

/**
 * Validate PDF-only uploads for Phase 2B initial document intake.
 */
export function validatePdfUploadFile(file: File | null | undefined): string | null {
  if (!file) {
    return 'Select a PDF file to stage for upload.'
  }

  if (file.size === 0) {
    return 'Selected PDF file is empty (0 bytes).'
  }

  if (file.size > MAX_UPLOAD_SIZE_BYTES) {
    return `File "${file.name}" exceeds the maximum allowed size of ${MAX_UPLOAD_SIZE_MB} MB.`
  }

  const lowerName = file.name.toLowerCase()
  const hasPdfExt = ALLOWED_PDF_EXTENSIONS.some((ext) => lowerName.endsWith(ext))
  if (!hasPdfExt) {
    return `Unsupported file type for "${file.name}". Only PDF (.pdf) files are supported currently.`
  }

  if (
    file.type &&
    !ALLOWED_PDF_MIME_TYPES.includes(
      file.type.toLowerCase() as (typeof ALLOWED_PDF_MIME_TYPES)[number],
    )
  ) {
    return `Unsupported MIME type "${file.type}" for "${file.name}". Expected application/pdf.`
  }

  return null
}
