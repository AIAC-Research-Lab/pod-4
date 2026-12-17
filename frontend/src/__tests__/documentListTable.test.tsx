import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { DocumentListTable } from '../components/DocumentListTable'
import type { DocumentRecord } from '../types/api'

const DOCUMENT: DocumentRecord = {
  document_id: '22222222-2222-4222-8222-222222222222',
  claim_id: '11111111-1111-4111-8111-111111111111',
  document_type: 'hospital_bill',
  file_name: 'synthetic_additional_bill.pdf',
  storage_bucket: 'local-temporary',
  storage_path: 'claim-id/synthetic_additional_bill.pdf',
  mime_type: 'application/pdf',
  page_count: null,
  ocr_applied: false,
  extracted_payload: {},
  created_at: '2026-12-13T08:20:00Z',
}

describe('DocumentListTable', () => {
  it('marks evidence uploaded after the supplied report time without implying reassessment', () => {
    render(
      <DocumentListTable
        documents={[DOCUMENT]}
        isLoading={false}
        sessionPreviewUrls={{}}
        assessmentGeneratedAt="2026-12-13T08:15:00Z"
        removeUnavailableReason="No removal route is available."
      />,
    )

    expect(screen.getByText('Received after assessment')).toBeInTheDocument()
    expect(
      screen.getByText(/No reassessment was triggered/i),
    ).toBeInTheDocument()
  })

  it('does not infer upload timing when an assessment timestamp is missing', () => {
    render(
      <DocumentListTable
        documents={[DOCUMENT]}
        isLoading={false}
        sessionPreviewUrls={{}}
        assessmentHasRun
      />,
    )

    expect(
      screen.getByText(/no assessment timestamp was supplied/i),
    ).toBeInTheDocument()
    expect(screen.queryByText('Received after assessment')).toBeNull()
  })

  it('offers removal only when the caller says it is permitted', () => {
    const onRemove = vi.fn()
    const { rerender } = render(
      <DocumentListTable
        documents={[DOCUMENT]}
        isLoading={false}
        sessionPreviewUrls={{}}
        canRemoveDocuments
        onRemoveDocument={onRemove}
      />,
    )

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Remove uploaded synthetic_additional_bill.pdf',
      }),
    )
    expect(onRemove).toHaveBeenCalledWith(DOCUMENT.document_id)

    rerender(
      <DocumentListTable
        documents={[DOCUMENT]}
        isLoading={false}
        sessionPreviewUrls={{}}
        removeUnavailableReason="Removal is unavailable for this status."
      />,
    )
    expect(
      screen.queryByRole('button', {
        name: 'Remove uploaded synthetic_additional_bill.pdf',
      }),
    ).toBeNull()
    expect(
      screen.getByText('Removal is unavailable for this status.'),
    ).toBeInTheDocument()
  })
})
