import { ArrowRight, FilePlus2, FolderOpen, Search } from 'lucide-react'
import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import type { Claim, ClaimStatus } from '../types/api'
import {
  CLAIM_STATUS_LABELS,
  formatDate,
  formatDateTime,
  formatMonetaryString,
} from '../utils/formatters'
import { ClaimStatusBadge } from './StatusBadge'

const FILTER_STATUSES: Array<'all' | ClaimStatus> = [
  'all',
  'submitted',
  'processing',
  'pending_human_review',
  'human_reviewed',
  'failed',
]

export function ClaimsQueueTable({
  claims,
  isLoading,
  statusFilter,
  onStatusFilterChange,
  searchQuery,
  onSearchQueryChange,
}: {
  claims: Claim[]
  isLoading: boolean
  statusFilter: 'all' | ClaimStatus
  onStatusFilterChange: (status: 'all' | ClaimStatus) => void
  searchQuery: string
  onSearchQueryChange: (query: string) => void
}) {
  const statusCounts = useMemo(() => {
    const counts: Record<'all' | ClaimStatus, number> = {
      all: claims.length,
      submitted: 0,
      processing: 0,
      pending_human_review: 0,
      human_reviewed: 0,
      failed: 0,
    }
    for (const claim of claims) {
      counts[claim.status] += 1
    }
    return counts
  }, [claims])

  const filteredClaims = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    return claims.filter((claim) => {
      if (statusFilter !== 'all' && claim.status !== statusFilter) {
        return false
      }
      if (!query) {
        return true
      }
      return (
        claim.claim_number.toLowerCase().includes(query) ||
        claim.policy_number.toLowerCase().includes(query) ||
        claim.patient_reference.toLowerCase().includes(query) ||
        (claim.hospital_name ?? '').toLowerCase().includes(query)
      )
    })
  }, [claims, searchQuery, statusFilter])

  return (
    <section
      aria-label="Claims queue"
      className="rounded-xl border border-slate-200 bg-white shadow-xs"
    >
      <div className="flex flex-col gap-4 border-b border-slate-200 p-4 lg:flex-row lg:items-center lg:justify-between">
        <div
          className="flex flex-wrap gap-1.5"
          role="tablist"
          aria-label="Filter claims by status"
        >
          {FILTER_STATUSES.map((status) => {
            const active = statusFilter === status
            const label =
              status === 'all' ? 'All' : CLAIM_STATUS_LABELS[status]
            return (
              <button
                key={status}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onStatusFilterChange(status)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  active
                    ? 'bg-sky-900 text-white'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                <span>{label}</span>
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[11px] tabular-nums ${
                    active
                      ? 'bg-sky-800 text-white'
                      : 'bg-white text-slate-600'
                  }`}
                >
                  {statusCounts[status]}
                </span>
              </button>
            )
          })}
        </div>

        <div className="relative w-full lg:w-72">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
            placeholder="Search claim, policy, hospital..."
            aria-label="Search claims"
            className="w-full rounded-lg border border-slate-300 bg-white py-2 pr-3 pl-9 text-sm text-slate-900 placeholder:text-slate-400 focus:border-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-800/15"
          />
        </div>
      </div>

      {isLoading ? (
        <div className="p-8 text-center text-sm text-slate-500">
          Loading claims queue...
        </div>
      ) : filteredClaims.length === 0 ? (
        <div className="p-10 text-center">
          <FolderOpen className="mx-auto h-9 w-9 text-slate-300" />
          <p className="mt-2 text-sm font-semibold text-slate-800">
            {claims.length === 0
              ? 'No synthetic claims registered yet'
              : 'No claims match the current filter'}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {claims.length === 0
              ? 'Create a synthetic hospitalisation claim to upload bills, discharge summaries, prescriptions, and policy documents.'
              : 'Clear your search query or switch the status filter tab.'}
          </p>
          {claims.length === 0 ? (
            <Link
              to="/claims/new"
              className="mt-4 inline-flex items-center gap-2 rounded-lg bg-sky-900 px-4 py-2 text-sm font-medium text-white hover:bg-sky-800"
            >
              <FilePlus2 className="h-4 w-4" />
              Create First Synthetic Claim
            </Link>
          ) : (
            <button
              type="button"
              onClick={() => {
                onStatusFilterChange('all')
                onSearchQueryChange('')
              }}
              className="mt-4 inline-flex items-center rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Reset Filters
            </button>
          )}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Claim / Policy</th>
                <th className="px-5 py-3">Patient Ref</th>
                <th className="px-5 py-3">Hospital &amp; Stay</th>
                <th className="px-5 py-3 text-right">Claimed Amount</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3">Updated</th>
                <th className="px-5 py-3 text-right">Workspace</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {filteredClaims.map((claim) => (
                <tr key={claim.claim_id} className="hover:bg-slate-50/80">
                  <td className="px-5 py-3.5">
                    <div className="font-semibold text-slate-900">
                      {claim.claim_number}
                    </div>
                    <div className="text-xs text-slate-500">
                      Policy: {claim.policy_number}
                    </div>
                  </td>
                  <td className="px-5 py-3.5 font-mono text-xs text-slate-700">
                    {claim.patient_reference}
                  </td>
                  <td className="px-5 py-3.5 text-xs text-slate-600">
                    <div className="font-medium text-slate-800">
                      {claim.hospital_name || 'Not specified'}
                    </div>
                    <div className="tabular-nums text-slate-500">
                      {formatDate(claim.admission_date)} →{' '}
                      {formatDate(claim.discharge_date)}
                    </div>
                  </td>
                  <td className="px-5 py-3.5 text-right font-medium text-slate-900 tabular-nums">
                    {formatMonetaryString(claim.claimed_amount, claim.currency)}
                  </td>
                  <td className="px-5 py-3.5">
                    <ClaimStatusBadge status={claim.status} />
                  </td>
                  <td className="px-5 py-3.5 text-xs text-slate-500 tabular-nums">
                    {formatDateTime(claim.updated_at)}
                  </td>
                  <td className="px-5 py-3.5 text-right">
                    <Link
                      to={`/claims/${claim.claim_id}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-semibold text-sky-900 transition hover:bg-sky-100"
                    >
                      Open
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
