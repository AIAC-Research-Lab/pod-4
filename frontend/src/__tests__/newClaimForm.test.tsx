import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { NewClaimForm } from '../components/NewClaimForm'

function renderForm(props: Partial<React.ComponentProps<typeof NewClaimForm>> = {}) {
  const onSubmit = props.onSubmit ?? vi.fn()
  render(
    <MemoryRouter>
      <NewClaimForm onSubmit={onSubmit} {...props} />
    </MemoryRouter>,
  )
  return { onSubmit }
}

describe('NewClaimForm', () => {
  it('shows inline validation errors for missing required fields and invalid dates/currency/amount', async () => {
    const onSubmit = vi.fn()
    renderForm({ onSubmit })

    fireEvent.change(screen.getByLabelText(/Admission Date/i), {
      target: { value: '2026-10-08' },
    })
    fireEvent.change(screen.getByLabelText(/Discharge Date/i), {
      target: { value: '2026-10-02' },
    })
    fireEvent.change(screen.getByLabelText(/Claimed Amount/i), {
      target: { value: '-100' },
    })
    fireEvent.change(screen.getByLabelText(/Currency/i), {
      target: { value: '12A' },
    })

    fireEvent.click(screen.getByRole('button', { name: /Create Claim/i }))

    expect(screen.getByText(/Claim number is required/i)).toBeInTheDocument()
    expect(screen.getByText(/Policy number is required/i)).toBeInTheDocument()
    expect(
      screen.getByText(/patient reference is required/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Discharge date cannot be earlier/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/non-negative decimal amount/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/3-letter ISO alphabetic code/i),
    ).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('fills synthetic example and submits normalized ClaimCreateRequest', async () => {
    const onSubmit = vi.fn()
    renderForm({ onSubmit })

    fireEvent.click(
      screen.getByRole('button', { name: /Fill Synthetic Example/i }),
    )
    fireEvent.click(screen.getByRole('button', { name: /Create Claim/i }))

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1)
    })

    const submitted = onSubmit.mock.calls[0][0]
    expect(submitted.claim_number).toMatch(/^SYN-CLM-2026-\d{3}$/)
    expect(submitted.policy_number).toBe('SYN-POL-9001')
    expect(submitted.patient_reference).toMatch(/^SYN-PAT-\d{3}$/)
    expect(submitted.hospital_name).toBe('Synthetic General Hospital')
    expect(submitted.claimed_amount).toBe('42500.00')
    expect(submitted.currency).toBe('INR')
    expect(submitted.metadata).toEqual({ synthetic: true })
  })

  it('uses the existing validation when editing prepopulated claim values', () => {
    const onSubmit = vi.fn()
    renderForm({
      mode: 'edit',
      initialValues: {
        claim_number: 'SYN-CLM-2026-101',
        policy_number: 'SYN-POL-9001',
        patient_reference: 'SYN-PAT-001',
        hospital_name: 'Synthetic General Hospital',
        admission_date: '2026-10-01',
        discharge_date: '2026-10-05',
        claimed_amount: '42500.00',
        currency: 'INR',
      },
      onSubmit,
    })

    fireEvent.change(screen.getByLabelText(/Claimed Amount/i), {
      target: { value: '-1' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save Claim Changes' }))

    expect(
      screen.getByText(/non-negative decimal amount/i),
    ).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
    expect(
      screen.queryByRole('button', { name: /Fill Synthetic Example/i }),
    ).toBeNull()
  })
})
