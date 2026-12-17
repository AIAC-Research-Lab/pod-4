import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import {
  getClaim,
  getClaimStatus,
  listClaimDocuments,
  listClaims,
  resetMockStore,
} from '../api'

const EDITABLE_CLAIM_ID = '10000000-0000-4000-8000-000000000101'
const SUBMITTED_CLAIM_ID = '10000000-0000-4000-8000-000000000102'
const PROCESSING_CLAIM_ID = '10000000-0000-4000-8000-000000000103'
const REVIEWED_CLAIM_ID = '10000000-0000-4000-8000-000000000104'
const FAILED_CLAIM_ID = '10000000-0000-4000-8000-000000000105'

function renderRoutes(initialEntry: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Existing claim editing and document management', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'true')
    resetMockStore()
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('prepopulates, validates, and updates the existing claim without replacing metadata or documents', async () => {
    const originalClaim = await getClaim(EDITABLE_CLAIM_ID)
    const originalDocuments = await listClaimDocuments(EDITABLE_CLAIM_ID)
    const originalCount = (await listClaims()).total
    renderRoutes(`/claims/${EDITABLE_CLAIM_ID}`)

    fireEvent.click(
      await screen.findByRole('link', { name: 'Edit Existing Claim' }),
    )
    expect(await screen.findByRole('form', { name: 'Edit existing claim form' }))
      .toBeInTheDocument()
    expect(screen.getByLabelText(/Claim Number/i)).toHaveValue(
      originalClaim.claim_number,
    )
    expect(screen.getByLabelText(/Policy Number/i)).toHaveValue(
      originalClaim.policy_number,
    )
    expect(screen.getByLabelText(/Patient Reference/i)).toHaveValue(
      originalClaim.patient_reference,
    )
    expect(screen.getByLabelText(/Hospital Name/i)).toHaveValue(
      originalClaim.hospital_name,
    )
    expect(screen.getByLabelText(/Admission Date/i)).toHaveValue(
      originalClaim.admission_date,
    )
    expect(screen.getByLabelText(/Discharge Date/i)).toHaveValue(
      originalClaim.discharge_date,
    )
    expect(screen.getByLabelText(/Claimed Amount/i)).toHaveValue(
      originalClaim.claimed_amount,
    )
    expect(screen.getByLabelText(/Currency/i)).toHaveValue(
      originalClaim.currency,
    )

    fireEvent.change(screen.getByLabelText(/Claim Number/i), {
      target: { value: 'SYN-CLM-2026-101-EDITED' },
    })
    fireEvent.change(screen.getByLabelText(/Hospital Name/i), {
      target: { value: 'Updated Synthetic General Hospital' },
    })
    fireEvent.change(screen.getByLabelText(/Claimed Amount/i), {
      target: { value: '45000.50' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save Claim Changes' }))

    await screen.findByText('SYN-CLM-2026-101-EDITED')
    const updatedClaim = await getClaim(EDITABLE_CLAIM_ID)
    expect(updatedClaim.claim_id).toBe(originalClaim.claim_id)
    expect(updatedClaim.hospital_name).toBe(
      'Updated Synthetic General Hospital',
    )
    expect(updatedClaim.claimed_amount).toBe('45000.50')
    expect(updatedClaim.policy_number).toBe(originalClaim.policy_number)
    expect(updatedClaim.patient_reference).toBe(originalClaim.patient_reference)
    expect(updatedClaim.admission_date).toBe(originalClaim.admission_date)
    expect(updatedClaim.discharge_date).toBe(originalClaim.discharge_date)
    expect(updatedClaim.currency).toBe(originalClaim.currency)
    expect(updatedClaim.status).toBe(originalClaim.status)
    expect(updatedClaim.metadata).toEqual(originalClaim.metadata)
    expect(await listClaimDocuments(EDITABLE_CLAIM_ID)).toEqual(
      originalDocuments,
    )
    expect((await listClaims()).total).toBe(originalCount)
  })

  it('shows a duplicate-number error without creating a second claim', async () => {
    const originalCount = (await listClaims()).total
    renderRoutes(`/claims/${SUBMITTED_CLAIM_ID}/edit`)

    const claimNumber = await screen.findByLabelText(/Claim Number/i)
    fireEvent.change(claimNumber, {
      target: { value: 'SYN-CLM-2026-101' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save Claim Changes' }))

    expect(
      await screen.findByText(/Claim number 'SYN-CLM-2026-101' already exists/i),
    ).toBeInTheDocument()
    expect((await listClaims()).total).toBe(originalCount)
    expect((await getClaim(SUBMITTED_CLAIM_ID)).claim_number).toBe(
      'SYN-CLM-2026-102',
    )
  })

  it('removes an existing document only when the mock workflow permits it', async () => {
    const initialStatus = await getClaimStatus(SUBMITTED_CLAIM_ID)
    expect(await listClaimDocuments(SUBMITTED_CLAIM_ID)).toHaveLength(1)
    renderRoutes(`/claims/${SUBMITTED_CLAIM_ID}`)

    expect(
      await screen.findByLabelText('Examiner decision (SIMULATED)'),
    ).toBeDisabled()
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Remove uploaded synthetic_bill_102.pdf',
      }),
    )
    await waitFor(async () => {
      expect(await listClaimDocuments(SUBMITTED_CLAIM_ID)).toHaveLength(0)
    })
    expect(await getClaimStatus(SUBMITTED_CLAIM_ID)).toEqual(initialStatus)
  })

  it.each([
    [PROCESSING_CLAIM_ID, /processing/i],
    [REVIEWED_CLAIM_ID, /no reopen workflow/i],
  ])(
    'explains unavailable edit and decision controls for %s',
    async (claimId, reason) => {
      renderRoutes(`/claims/${claimId}`)

      expect(
        await screen.findByRole('button', { name: 'Edit Existing Claim' }),
      ).toBeDisabled()
      expect(screen.getAllByText(reason).length).toBeGreaterThan(0)
      expect(
        screen.getByLabelText('Examiner decision (SIMULATED)'),
      ).toBeDisabled()
    },
  )

  it('allows failed-claim correction but explains that failure is not cleared or rerun', async () => {
    renderRoutes(`/claims/${FAILED_CLAIM_ID}`)

    expect(
      await screen.findByRole('link', { name: 'Edit Existing Claim' }),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/do not clear the failure or trigger a retry/i),
    ).toBeInTheDocument()
    expect(
      screen.getByLabelText('Examiner decision (SIMULATED)'),
    ).toBeDisabled()
    expect(
      await screen.findByText(
        'Document Intelligence could not parse blurry scanned image (synthetic fixture).',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByText(/MOCK_MODE:/)).toBeNull()
  })
})
