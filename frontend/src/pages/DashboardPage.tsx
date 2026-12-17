import { FilePlus2, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiErrorAlert } from '../components/ApiErrorAlert'
import { ClaimsQueueTable } from '../components/ClaimsQueueTable'
import { DashboardSummaryCards } from '../components/DashboardSummaryCards'
import { RecentClaimsList } from '../components/RecentClaimsList'
import { useClaims } from '../hooks/useClaims'
import type { ClaimStatus } from '../types/api'

export function DashboardPage() {
  const { data, isLoading, isError, error, refetch, isFetching } = useClaims()
  const [statusFilter, setStatusFilter] = useState<'all' | ClaimStatus>('all')
  const [searchQuery, setSearchQuery] = useState('')

  const items = data?.items ?? []

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-xs sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Reviewer Dashboard
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Monitor synthetic hospitalisation claims, pending pipeline runs,
            and advisory assessments awaiting human review.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => void refetch()}
            disabled={isFetching}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw
              className={`h-4 w-4 ${isFetching ? 'animate-spin' : ''}`}
            />
            Refresh
          </button>
          <Link
            to="/claims/new"
            className="inline-flex items-center gap-2 rounded-lg bg-sky-900 px-4 py-2 text-sm font-medium text-white shadow-xs transition hover:bg-sky-800"
          >
            <FilePlus2 className="h-4 w-4" />
            New Synthetic Claim
          </Link>
        </div>
      </section>

      {isError && (
        <ApiErrorAlert
          error={error}
          title="Unable to Load Claims Dashboard"
        />
      )}

      <DashboardSummaryCards
        claims={items}
        isLoading={isLoading}
        onSelectStatus={(status) => setStatusFilter(status)}
      />

      <RecentClaimsList claims={items} isLoading={isLoading} />

      <ClaimsQueueTable
        claims={items}
        isLoading={isLoading}
        statusFilter={statusFilter}
        onStatusFilterChange={setStatusFilter}
        searchQuery={searchQuery}
        onSearchQueryChange={setSearchQuery}
      />
    </div>
  )
}
