import { FilePlus2, Loader2, Sparkles } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link } from 'react-router-dom'
import type { ClaimCreateRequest } from '../types/api'
import {
  type ClaimFormErrors,
  type ClaimFormValues,
  toClaimCreateRequest,
  validateClaimForm,
} from '../utils/validation'
import { ApiErrorAlert } from './ApiErrorAlert'

export const INITIAL_CLAIM_FORM_VALUES: ClaimFormValues = {
  claim_number: '',
  policy_number: '',
  patient_reference: '',
  hospital_name: '',
  admission_date: '',
  discharge_date: '',
  claimed_amount: '0.00',
  currency: 'INR',
}

export function NewClaimForm({
  onSubmit,
  isSubmitting = false,
  submitError = null,
  submitLabel,
  cancelTo = '/',
  extraSection,
  mode = 'create',
  initialValues,
}: {
  onSubmit: (payload: ClaimCreateRequest) => Promise<void> | void
  isSubmitting?: boolean
  submitError?: unknown
  submitLabel?: string
  cancelTo?: string
  extraSection?: ReactNode
  mode?: 'create' | 'edit'
  initialValues?: ClaimFormValues
}) {
  const [values, setValues] = useState<ClaimFormValues>(
    initialValues ?? INITIAL_CLAIM_FORM_VALUES,
  )
  const [fieldErrors, setFieldErrors] = useState<ClaimFormErrors>({})

  function updateField(field: keyof ClaimFormValues, value: string) {
    setValues((prev) => ({ ...prev, [field]: value }))
    setFieldErrors((prev) => {
      if (!prev[field]) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }

  function fillSyntheticExample() {
    const suffix = String(Math.floor(100 + Math.random() * 900))
    setValues({
      claim_number: `SYN-CLM-2026-${suffix}`,
      policy_number: 'SYN-POL-9001',
      patient_reference: `SYN-PAT-${suffix}`,
      hospital_name: 'Synthetic General Hospital',
      admission_date: '2026-10-01',
      discharge_date: '2026-10-05',
      claimed_amount: '42500.00',
      currency: 'INR',
    })
    setFieldErrors({})
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    const errors = validateClaimForm(values)
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors)
      return
    }

    await onSubmit(toClaimCreateRequest(values))
  }

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      className="space-y-6"
      noValidate
      aria-label={
        mode === 'edit' ? 'Edit existing claim form' : 'New synthetic claim form'
      }
    >
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <FilePlus2 className="h-5 w-5 text-sky-900" />
              <h1 className="text-xl font-semibold text-slate-900">
                {mode === 'edit'
                  ? 'Edit Existing Synthetic Claim'
                  : 'Register Synthetic Hospitalisation Claim'}
              </h1>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              {mode === 'edit'
                ? 'Update the existing claim record. Its claim ID, status, documents, and metadata are preserved.'
                : 'Use synthetic or anonymized identifiers only. Never enter real patient PII or PHI.'}
            </p>
          </div>

          {mode === 'create' && (
            <button
              type="button"
              onClick={fillSyntheticExample}
              disabled={isSubmitting}
              className="inline-flex items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-900 transition hover:bg-sky-100 disabled:opacity-60"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Fill Synthetic Example
            </button>
          )}
        </div>

        <div className="mt-5 space-y-6">
          <div>
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Claim &amp; Policy Information
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="claim_number"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Claim Number *
                </label>
                <input
                  id="claim_number"
                  name="claim_number"
                  type="text"
                  value={values.claim_number}
                  disabled={isSubmitting}
                  onChange={(e) => updateField('claim_number', e.target.value)}
                  placeholder="SYN-CLM-2026-001"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
                {fieldErrors.claim_number && (
                  <p className="mt-1 text-xs text-rose-700" role="alert">
                    {fieldErrors.claim_number}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="policy_number"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Policy Number *
                </label>
                <input
                  id="policy_number"
                  name="policy_number"
                  type="text"
                  value={values.policy_number}
                  disabled={isSubmitting}
                  onChange={(e) => updateField('policy_number', e.target.value)}
                  placeholder="SYN-POL-9001"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
                {fieldErrors.policy_number && (
                  <p className="mt-1 text-xs text-rose-700" role="alert">
                    {fieldErrors.policy_number}
                  </p>
                )}
              </div>
            </div>
          </div>

          <div className="border-t border-slate-100 pt-5">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Synthetic Patient Information
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="patient_reference"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Patient Reference (Synthetic) *
                </label>
                <input
                  id="patient_reference"
                  name="patient_reference"
                  type="text"
                  value={values.patient_reference}
                  disabled={isSubmitting}
                  onChange={(e) =>
                    updateField('patient_reference', e.target.value)
                  }
                  placeholder="SYN-PAT-001"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
                {fieldErrors.patient_reference && (
                  <p className="mt-1 text-xs text-rose-700" role="alert">
                    {fieldErrors.patient_reference}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="hospital_name"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Hospital Name
                </label>
                <input
                  id="hospital_name"
                  name="hospital_name"
                  type="text"
                  value={values.hospital_name}
                  disabled={isSubmitting}
                  onChange={(e) => updateField('hospital_name', e.target.value)}
                  placeholder="Synthetic General Hospital"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
                {fieldErrors.hospital_name && (
                  <p className="mt-1 text-xs text-rose-700" role="alert">
                    {fieldErrors.hospital_name}
                  </p>
                )}
              </div>
            </div>
          </div>

          <div className="border-t border-slate-100 pt-5">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Admission, Discharge &amp; Claimed Amount
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="admission_date"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Admission Date
                </label>
                <input
                  id="admission_date"
                  name="admission_date"
                  type="date"
                  value={values.admission_date}
                  disabled={isSubmitting}
                  onChange={(e) => updateField('admission_date', e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
              </div>

              <div>
                <label
                  htmlFor="discharge_date"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Discharge Date
                </label>
                <input
                  id="discharge_date"
                  name="discharge_date"
                  type="date"
                  value={values.discharge_date}
                  disabled={isSubmitting}
                  onChange={(e) => updateField('discharge_date', e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
                {fieldErrors.discharge_date && (
                  <p className="mt-1 text-xs text-rose-700" role="alert">
                    {fieldErrors.discharge_date}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="claimed_amount"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Claimed Amount *
                </label>
                <input
                  id="claimed_amount"
                  name="claimed_amount"
                  type="text"
                  inputMode="decimal"
                  value={values.claimed_amount}
                  disabled={isSubmitting}
                  onChange={(e) => updateField('claimed_amount', e.target.value)}
                  placeholder="42500.00"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 tabular-nums focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
                {fieldErrors.claimed_amount && (
                  <p className="mt-1 text-xs text-rose-700" role="alert">
                    {fieldErrors.claimed_amount}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="currency"
                  className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Currency (3-Letter ISO) *
                </label>
                <input
                  id="currency"
                  name="currency"
                  type="text"
                  maxLength={3}
                  value={values.currency}
                  disabled={isSubmitting}
                  onChange={(e) =>
                    updateField('currency', e.target.value.toUpperCase())
                  }
                  placeholder="INR"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
                />
                {fieldErrors.currency && (
                  <p className="mt-1 text-xs text-rose-700" role="alert">
                    {fieldErrors.currency}
                  </p>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      {extraSection}

      {Boolean(submitError) && (
        <ApiErrorAlert
          error={submitError}
          title={
            mode === 'edit'
              ? 'Could Not Save Claim Changes'
              : 'Could Not Register Claim'
          }
        />
      )}

      <div className="flex flex-wrap items-center justify-end gap-3 rounded-xl border border-slate-200 bg-white px-6 py-4 shadow-xs">
        <Link
          to={cancelTo}
          className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Cancel
        </Link>
        <button
          type="submit"
          disabled={isSubmitting}
          className="inline-flex items-center gap-2 rounded-lg bg-sky-900 px-4 py-2 text-sm font-medium text-white shadow-xs transition hover:bg-sky-800 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          {isSubmitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              {mode === 'edit' ? 'Saving Changes...' : 'Submitting Claim...'}
            </>
          ) : (
            <>
              <FilePlus2 className="h-4 w-4" />
              {submitLabel ??
                (mode === 'edit' ? 'Save Claim Changes' : 'Create Claim')}
            </>
          )}
        </button>
      </div>
    </form>
  )
}
