import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { listClaimDocuments, resetMockStore } from '../api'
import {
  DocumentUploadPanel,
  type StagedDocument,
} from '../components/DocumentUploadPanel'
import { MAX_UPLOAD_SIZE_BYTES } from '../utils/validation'

function renderWithQueryClient(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  })
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>,
  )
}

function ControlledHarness({
  onChangeSpy,
}: {
  onChangeSpy?: (docs: StagedDocument[]) => void
}) {
  const [staged, setStaged] = useState<StagedDocument[]>([])
  return (
    <DocumentUploadPanel
      stagedDocuments={staged}
      onStagedDocumentsChange={(next) => {
        setStaged(next)
        onChangeSpy?.(next)
      }}
    />
  )
}

describe('DocumentUploadPanel', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'true')
    resetMockStore()
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('rejects non-PDF files, empty PDFs, and oversized PDFs', () => {
    renderWithQueryClient(<ControlledHarness />)

    const input = screen.getByLabelText(/Add PDF File/i)

    const pngFile = new File(['pngbytes'], 'scan.png', { type: 'image/png' })
    fireEvent.change(input, { target: { files: [pngFile] } })
    expect(screen.getByText(/Only PDF \(\.pdf\) files/i)).toBeInTheDocument()

    const emptyPdf = new File([], 'empty.pdf', { type: 'application/pdf' })
    fireEvent.change(input, { target: { files: [emptyPdf] } })
    expect(screen.getByText(/empty \(0 bytes\)/i)).toBeInTheDocument()

    const oversizedPdf = new File(['%PDF-1.4'], 'too_big.pdf', {
      type: 'application/pdf',
    })
    Object.defineProperty(oversizedPdf, 'size', {
      value: MAX_UPLOAD_SIZE_BYTES + 1,
    })
    fireEvent.change(input, { target: { files: [oversizedPdf] } })
    expect(screen.getByText(/exceeds the maximum allowed size/i)).toBeInTheDocument()
  })

  it('stages categorized PDFs and lets user remove a file before submission', () => {
    const onChangeSpy = vi.fn()
    renderWithQueryClient(<ControlledHarness onChangeSpy={onChangeSpy} />)

    const categorySelect = screen.getByLabelText(/Document Category/i)
    const input = screen.getByLabelText(/Add PDF File/i)

    fireEvent.change(categorySelect, { target: { value: 'hospital_bill' } })
    const billPdf = new File(['%PDF-1.4 bill'], 'bill.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(input, { target: { files: [billPdf] } })

    fireEvent.change(categorySelect, { target: { value: 'discharge_summary' } })
    const summaryPdf = new File(['%PDF-1.4 summary'], 'summary.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(input, { target: { files: [summaryPdf] } })

    expect(screen.getByText('2 staged')).toBeInTheDocument()
    expect(screen.getByText('bill.pdf')).toBeInTheDocument()
    expect(screen.getByText('summary.pdf')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Remove bill.pdf' }))

    expect(screen.getByText('1 staged')).toBeInTheDocument()
    expect(screen.queryByText('bill.pdf')).not.toBeInTheDocument()
    expect(screen.getByText('summary.pdf')).toBeInTheDocument()

    const latestCall = onChangeSpy.mock.calls.at(-1)?.[0] as StagedDocument[]
    expect(latestCall).toHaveLength(1)
    expect(latestCall[0].file.name).toBe('summary.pdf')
    expect(latestCall[0].documentType).toBe('discharge_summary')
  })

  it('adds multiple categorized PDFs to existing mock documents without replacing them', async () => {
    const claimId = '10000000-0000-4000-8000-000000000101'
    const originalDocuments = await listClaimDocuments(claimId)
    renderWithQueryClient(
      <DocumentUploadPanel claimId={claimId} />,
    )

    const categorySelect = screen.getByLabelText(/Document Category/i)
    const input = screen.getByLabelText(/Add PDF File/i)
    const billFile = new File(['%PDF-1.4 bill'], 'additional_bill.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(categorySelect, { target: { value: 'hospital_bill' } })
    fireEvent.change(input, { target: { files: [billFile] } })

    const policyFile = new File(['%PDF-1.4 policy'], 'policy_terms.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(categorySelect, { target: { value: 'policy_document' } })
    fireEvent.change(input, { target: { files: [policyFile] } })

    expect(screen.getByText('2 staged')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Upload 2 Documents/i }))

    await waitFor(() => {
      expect(
        screen.getByText(
          /Uploaded 2 document\(s\): additional_bill\.pdf, policy_terms\.pdf/i,
        ),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('0 staged')).toBeInTheDocument()
    const updatedDocuments = await listClaimDocuments(claimId)
    expect(updatedDocuments).toHaveLength(originalDocuments.length + 2)
    expect(updatedDocuments.slice(0, originalDocuments.length)).toEqual(
      originalDocuments,
    )
    expect(updatedDocuments.at(-2)?.document_type).toBe('hospital_bill')
    expect(updatedDocuments.at(-1)?.document_type).toBe('policy_document')
  })
})
