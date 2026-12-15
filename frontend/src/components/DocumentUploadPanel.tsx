import { CheckCircle2, FileText, FileUp, Loader2, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { uploadClaimDocument } from '../api'
import { useQueryClient } from '@tanstack/react-query'
import { claimQueryKeys } from '../hooks/useClaims'
import type { DocumentType, DocumentUploadResponse } from '../types/api'
import { DOCUMENT_TYPE_LABELS } from '../utils/formatters'
import { MAX_UPLOAD_SIZE_MB, validatePdfUploadFile } from '../utils/validation'
import { ApiErrorAlert } from './ApiErrorAlert'

export interface StagedDocument {
  id: string
  file: File
  documentType: DocumentType
}

const DOCUMENT_TYPES = Object.keys(DOCUMENT_TYPE_LABELS) as DocumentType[]

function createStagedId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `staged-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function DocumentUploadPanel({
  claimId,
  disabled = false,
  stagedDocuments: controlledStaged,
  onStagedDocumentsChange,
  onUploaded,
}: {
  claimId?: string
  disabled?: boolean
  stagedDocuments?: StagedDocument[]
  onStagedDocumentsChange?: (docs: StagedDocument[]) => void
  onUploaded?: (
    documentId: string,
    previewUrl: string,
    fileSize: number,
  ) => void
}) {
  const queryClient = useQueryClient()
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [selectedCategory, setSelectedCategory] =
    useState<DocumentType>('hospital_bill')
  const [internalStaged, setInternalStaged] = useState<StagedDocument[]>([])
  const [isDragging, setIsDragging] = useState(false)
  const [clientErrors, setClientErrors] = useState<string[]>([])
  const [isUploading, setIsUploading] = useState(false)
  const [uploadError, setUploadError] = useState<unknown>(null)
  const [uploadedResponses, setUploadedResponses] = useState<
    DocumentUploadResponse[]
  >([])

  const isControlled =
    controlledStaged !== undefined && onStagedDocumentsChange !== undefined
  const staged = isControlled ? controlledStaged : internalStaged

  function updateStaged(next: StagedDocument[]) {
    if (isControlled) {
      onStagedDocumentsChange(next)
    } else {
      setInternalStaged(next)
    }
  }

  function handleAddFiles(fileList: FileList | File[] | null) {
    if (!fileList || fileList.length === 0) {
      return
    }

    setUploadedResponses([])
    setUploadError(null)

    const errors: string[] = []
    const additions: StagedDocument[] = []

    for (const file of Array.from(fileList)) {
      const validationError = validatePdfUploadFile(file)
      if (validationError) {
        errors.push(validationError)
        continue
      }

      const alreadyStaged = [...staged, ...additions].some(
        (item) =>
          item.file.name === file.name &&
          item.file.size === file.size &&
          item.documentType === selectedCategory,
      )
      if (alreadyStaged) {
        errors.push(
          `"${file.name}" is already staged under ${DOCUMENT_TYPE_LABELS[selectedCategory]}.`,
        )
        continue
      }

      additions.push({
        id: createStagedId(),
        file,
        documentType: selectedCategory,
      })
    }

    setClientErrors(errors)
    if (additions.length > 0) {
      updateStaged([...staged, ...additions])
    }

    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  function handleRemoveStaged(id: string) {
    setClientErrors([])
    updateStaged(staged.filter((item) => item.id !== id))
  }

  function handleCategoryChange(id: string, nextCategory: DocumentType) {
    updateStaged(
      staged.map((item) =>
        item.id === id ? { ...item, documentType: nextCategory } : item,
      ),
    )
  }

  async function handleDirectUpload() {
    if (!claimId || staged.length === 0) {
      return
    }

    setIsUploading(true)
    setUploadError(null)
    setClientErrors([])

    const completed: DocumentUploadResponse[] = []
    const remaining = [...staged]

    try {
      for (const item of staged) {
        const response = await uploadClaimDocument(
          claimId,
          item.documentType,
          item.file,
        )
        completed.push(response)

        if (onUploaded && typeof URL.createObjectURL === 'function') {
          onUploaded(
            response.document.document_id,
            URL.createObjectURL(item.file),
            item.file.size,
          )
        }

        const idx = remaining.findIndex((entry) => entry.id === item.id)
        if (idx >= 0) {
          remaining.splice(idx, 1)
        }
      }

      setUploadedResponses(completed)
      updateStaged([])
      await queryClient.invalidateQueries({
        queryKey: claimQueryKeys.documents(claimId),
      })
    } catch (err) {
      setUploadError(err)
      updateStaged(remaining)
      if (completed.length > 0) {
        setUploadedResponses(completed)
        await queryClient.invalidateQueries({
          queryKey: claimQueryKeys.documents(claimId),
        })
      }
    } finally {
      setIsUploading(false)
    }
  }

  const uploadButtonLabel =
    staged.length > 1
      ? `Upload ${staged.length} Documents`
      : 'Upload Document'

  return (
    <section
      aria-label="Document upload"
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
    >
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            {isControlled
              ? 'Stage Synthetic Claim Documents (Optional)'
              : 'Upload Synthetic Claim Documents'}
          </h2>
          <p className="text-xs text-slate-500">
            PDF (.pdf) files only · Max {MAX_UPLOAD_SIZE_MB} MB per file ·
            Existing documents are preserved when new files are uploaded.
          </p>
        </div>
        <span className="rounded-md bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-slate-700">
          {staged.length} staged
        </span>
      </div>

      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="document-type-select"
              className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Document Category
            </label>
            <select
              id="document-type-select"
              value={selectedCategory}
              disabled={disabled || isUploading}
              onChange={(e) =>
                setSelectedCategory(e.target.value as DocumentType)
              }
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15 disabled:bg-slate-100"
            >
              {DOCUMENT_TYPES.map((type) => (
                <option key={type} value={type}>
                  {DOCUMENT_TYPE_LABELS[type]}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="claim-document-file"
              className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Add PDF File(s)
            </label>
            <div
              onDragOver={(e) => {
                e.preventDefault()
                if (!disabled && !isUploading) setIsDragging(true)
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(e) => {
                e.preventDefault()
                setIsDragging(false)
                if (!disabled && !isUploading) {
                  handleAddFiles(e.dataTransfer.files)
                }
              }}
              className={`flex items-center justify-between gap-3 rounded-lg border border-dashed px-3 py-2 text-sm transition ${
                isDragging
                  ? 'border-sky-700 bg-sky-50'
                  : 'border-slate-300 bg-slate-50/60'
              }`}
            >
              <input
                ref={fileInputRef}
                id="claim-document-file"
                type="file"
                multiple
                accept=".pdf,application/pdf"
                disabled={disabled || isUploading}
                onChange={(e) => handleAddFiles(e.target.files)}
                className="w-full text-xs text-slate-700 file:mr-3 file:rounded-md file:border-0 file:bg-sky-900 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-white hover:file:bg-sky-800"
              />
            </div>
          </div>
        </div>

        {clientErrors.length > 0 && (
          <div
            className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900"
            role="alert"
          >
            {clientErrors.map((errMsg, index) => (
              <div key={`${errMsg}-${index}`}>{errMsg}</div>
            ))}
          </div>
        )}

        {staged.length > 0 ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50/70">
            <div className="border-b border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700">
              Staged Files ({staged.length}) — Ready for{' '}
              {isControlled ? 'Claim Submission' : 'Upload'}
            </div>
            <ul className="divide-y divide-slate-200">
              {staged.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-col gap-2 px-3.5 py-2.5 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    <FileText className="h-4 w-4 shrink-0 text-sky-800" />
                    <div className="min-w-0">
                      <div className="truncate text-xs font-medium text-slate-900">
                        {item.file.name}
                      </div>
                      <div className="text-[11px] text-slate-500 tabular-nums">
                        {formatFileSize(item.file.size)} · PDF
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <select
                      aria-label={`Category for ${item.file.name}`}
                      value={item.documentType}
                      disabled={disabled || isUploading}
                      onChange={(e) =>
                        handleCategoryChange(
                          item.id,
                          e.target.value as DocumentType,
                        )
                      }
                      className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800 focus:border-sky-800 focus:outline-none"
                    >
                      {DOCUMENT_TYPES.map((type) => (
                        <option key={type} value={type}>
                          {DOCUMENT_TYPE_LABELS[type]}
                        </option>
                      ))}
                    </select>

                    <button
                      type="button"
                      disabled={disabled || isUploading}
                      onClick={() => handleRemoveStaged(item.id)}
                      aria-label={`Remove ${item.file.name}`}
                      className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-800 transition hover:bg-rose-100 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Remove
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <div className="rounded-lg border border-slate-200 bg-slate-50/50 px-4 py-3 text-xs text-slate-500">
            No PDFs staged yet. Choose a document category and select or drop
            one or more synthetic PDF files.
          </div>
        )}

        {Boolean(uploadError) && (
          <ApiErrorAlert
            error={uploadError}
            title="Document Upload Failed"
          />
        )}

        {uploadedResponses.length > 0 && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
            <div className="flex items-center gap-1.5 font-semibold">
              <CheckCircle2 className="h-4 w-4 text-emerald-700" />
              Uploaded {uploadedResponses.length} document(s):{' '}
              {uploadedResponses.map((r) => r.document.file_name).join(', ')}
            </div>
            <p className="mt-1 text-emerald-800">
              {uploadedResponses[0].persistence_notice}
            </p>
          </div>
        )}

        {!isControlled && claimId && (
          <div className="flex justify-end">
            <button
              type="button"
              disabled={disabled || staged.length === 0 || isUploading}
              onClick={() => void handleDirectUpload()}
              className="inline-flex items-center gap-2 rounded-lg bg-sky-900 px-4 py-2 text-sm font-medium text-white shadow-xs transition hover:bg-sky-800 disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              {isUploading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Uploading...
                </>
              ) : (
                <>
                  <FileUp className="h-4 w-4" />
                  {uploadButtonLabel}
                </>
              )}
            </button>
          </div>
        )}
      </div>
    </section>
  )
}
