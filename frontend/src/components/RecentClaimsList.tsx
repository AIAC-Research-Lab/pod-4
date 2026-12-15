import { ArrowRight, Clock3 } from 'lucide-react'
import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import type { Claim } from '../types/api'
import { formatDateTime, formatMonetaryString } from '../utils/formatters'
import { ClaimStatusBadge } from './StatusBadge'

export function RecentClaimsList({
  claims,
  isLoading,
  limit = 5,
}: {
  claims: Claim[]
  isLoading: boolean
  limit?: number
}) {
  const recentClaims = useMemo(
    () =>
      [...claims]
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
        .slice(0, limit),
    [claims, limit],
  )

  return (
    <section
      aria-label="Recent claims"
      className="rounded-xl border border-slate-200 bg-white shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-4">
        <div className="flex items-center gap-2">
          <Clock3 className="h-4 w-4 text-sky-900" />
          <h2 className="text-base font-semibold text-slate-900">
            Recent Claims
          </h2>
        </div>
        <Link
          to="/claims"
          className="inline-flex items-center gap-1 text-xs font-semibold text-sky-900 hover:underline"
        >
          View full claims queue
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {isLoading ? (
        <div className="p-6 text-sm text-slate-500">
          Loading recent claims...
        </div>
      ) : recentClaims.length === 0 ? (
        <div className="p-6 text-sm text-slate-500">
          No recent claims available.
        </div>
      ) : (
        <ul className="divide-y divide-slate-200">
          {recentClaims.map((claim) => (
            <li
              key={claim.claim_id}
              className="flex flex-col gap-3 px-5 py-3.5 transition hover:bg-slate-50/70 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-2.5">
                  <Link
                    to={`/claims/${claim.claim_id}`}
                    className="font-semibold text-slate-900 hover:text-sky-900 hover:underline"
                  >
                    {claim.claim_number}
                  </Link>
                  <ClaimStatusBadge status={claim.status} />
                </div>
                <div className="text-xs text-slate-600">
                  {claim.hospital_name || 'Hospital not specified'} · Policy{' '}
                  <span className="font-medium text-slate-800">
                    {claim.policy_number}
                  </span>{' '}
                  · Patient{' '}
                  <code className="rounded bg-slate-100 px-1 py-0.5 text-[11px]">
                    {claim.patient_reference}
                  </code>
                </div>
              </div>

              <div className="flex items-center justify-between gap-4 sm:justify-end">
                <div className="text-right">
                  <div className="text-sm font-semibold text-slate-900 tabular-nums">
                    {formatMonetaryString(claim.claimed_amount, claim.currency)}
                  </div>
                  <div className="text-[11px] text-slate-500 tabular-nums">
                    Updated {formatDateTime(claim.updated_at)}
                  </div>
                </div>
                <Link
                  to={`/claims/${claim.claim_id}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:border-sky-200 hover:bg-sky-50 hover:text-sky-900"
                >
                  Open
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
