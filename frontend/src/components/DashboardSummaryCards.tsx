import { AlertTriangle, CheckCircle2, Clock, FolderKanban } from 'lucide-react'
import { useMemo } from 'react'
import type { Claim, ClaimStatus } from '../types/api'

export interface DashboardMetrics {
  totalClaims: number
  pendingAssessments: number
  completedAssessments: number
  requiringAttention: number
}

export function computeDashboardMetrics(claims: Claim[]): DashboardMetrics {
  let pendingAssessments = 0
  let completedAssessments = 0
  let requiringAttention = 0

  for (const claim of claims) {
    if (claim.status === 'submitted' || claim.status === 'processing') {
      pendingAssessments += 1
    }
    if (
      claim.status === 'pending_human_review' ||
      claim.status === 'human_reviewed'
    ) {
      completedAssessments += 1
    }
    if (claim.status === 'failed' || claim.status === 'pending_human_review') {
      requiringAttention += 1
    }
  }

  return {
    totalClaims: claims.length,
    pendingAssessments,
    completedAssessments,
    requiringAttention,
  }
}

export function DashboardSummaryCards({
  claims,
  isLoading,
  onSelectStatus,
}: {
  claims: Claim[]
  isLoading: boolean
  onSelectStatus?: (status: 'all' | ClaimStatus) => void
}) {
  const metrics = useMemo(() => computeDashboardMetrics(claims), [claims])

  const cards: Array<{
    key: string
    label: string
    value: number
    description: string
    icon: typeof FolderKanban
    tone: string
    filterTarget?: 'all' | ClaimStatus
  }> = [
    {
      key: 'total',
      label: 'Total Claims',
      value: metrics.totalClaims,
      description: 'All synthetic claims registered',
      icon: FolderKanban,
      tone: 'border-slate-200 bg-white text-sky-900',
      filterTarget: 'all',
    },
    {
      key: 'pending',
      label: 'Pending Assessments',
      value: metrics.pendingAssessments,
      description: 'Submitted or currently processing',
      icon: Clock,
      tone: 'border-sky-200 bg-sky-50/40 text-sky-900',
      filterTarget: 'submitted',
    },
    {
      key: 'completed',
      label: 'Completed Assessments',
      value: metrics.completedAssessments,
      description: 'Advisory reports generated (human review)',
      icon: CheckCircle2,
      tone: 'border-emerald-200 bg-emerald-50/40 text-emerald-900',
      filterTarget: 'human_reviewed',
    },
    {
      key: 'attention',
      label: 'Claims Requiring Attention',
      value: metrics.requiringAttention,
      description: 'Pending human review or failed runs',
      icon: AlertTriangle,
      tone: 'border-amber-200 bg-amber-50/50 text-amber-900',
      filterTarget: 'pending_human_review',
    },
  ]

  return (
    <section
      aria-label="Dashboard summary metrics"
      className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
    >
      {cards.map((card) => {
        const Icon = card.icon
        return (
          <div
            key={card.key}
            className={`rounded-xl border p-5 shadow-xs transition ${card.tone}`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                {card.label}
              </span>
              <Icon className="h-4 w-4 shrink-0 opacity-80" />
            </div>
            <div className="mt-2 text-3xl font-semibold tracking-tight text-slate-900 tabular-nums">
              {isLoading ? '—' : card.value}
            </div>
            <div className="mt-1 flex items-center justify-between gap-2">
              <p className="text-xs text-slate-600">{card.description}</p>
              {onSelectStatus && card.filterTarget && (
                <button
                  type="button"
                  onClick={() => onSelectStatus(card.filterTarget!)}
                  className="shrink-0 text-xs font-semibold text-sky-900 hover:underline"
                >
                  Filter
                </button>
              )}
            </div>
          </div>
        )
      })}
    </section>
  )
}
