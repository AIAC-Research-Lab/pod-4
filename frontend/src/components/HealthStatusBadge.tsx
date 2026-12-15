import { Activity, AlertCircle, Database, FlaskConical, RefreshCw } from 'lucide-react'
import { isMockApiEnabled } from '../api'
import { useHealth } from '../hooks/useHealth'

export function HealthStatusBadge() {
  const { data, isLoading, isError, error, refetch, isFetching } = useHealth()
  const frontendMockActive = isMockApiEnabled()

  if (isLoading) {
    return (
      <div
        className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-600"
        role="status"
        aria-live="polite"
      >
        <RefreshCw className="h-3.5 w-3.5 animate-spin text-slate-500" />
        <span>Checking API health...</span>
      </div>
    )
  }

  if (isError || !data) {
    const message =
      error instanceof Error ? error.message : 'Unable to reach FastAPI backend'

    return (
      <div
        className="inline-flex items-center gap-2 rounded-full border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-800"
        role="status"
        aria-live="polite"
        title={message}
      >
        <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-600" />
        <span>Backend Offline</span>
        <button
          type="button"
          onClick={() => void refetch()}
          className="ml-1 inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[11px] font-semibold text-rose-900 transition hover:bg-rose-200"
        >
          <RefreshCw className={`h-3 w-3 ${isFetching ? 'animate-spin' : ''}`} />
          Retry
        </button>
      </div>
    )
  }

  const isHealthy = data.status.toLowerCase() === 'ok'

  return (
    <div
      className="flex flex-wrap items-center gap-2"
      role="status"
      aria-live="polite"
    >
      {frontendMockActive ? (
        <span
          className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700"
          title="Frontend mock responses are active; backend reachability has not been checked."
        >
          <Activity className="h-3.5 w-3.5 text-slate-500" />
          <span>Backend not checked</span>
          <span className="text-slate-400">·</span>
          <span className="capitalize">{data.environment}</span>
        </span>
      ) : (
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${
            isHealthy
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : 'border-amber-200 bg-amber-50 text-amber-800'
          }`}
        >
          <Activity
            className={`h-3.5 w-3.5 ${
              isHealthy ? 'text-emerald-600' : 'text-amber-600'
            }`}
          />
          <span>API: {data.status.toUpperCase()}</span>
          <span className="text-slate-400">·</span>
          <span className="capitalize">{data.environment}</span>
        </span>
      )}

      {frontendMockActive && (
        <span
          className="inline-flex items-center gap-1 rounded-full border border-sky-200 bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-900"
          title="Serving frontend mock responses. Claim edits and document removals are in-memory only; the backend was not contacted."
        >
          <FlaskConical className="h-3.5 w-3.5 text-sky-700" />
          Frontend Mock API
        </span>
      )}

      {data.mock_agents && !frontendMockActive && (
        <span
          className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800"
          title="Backend is running in synthetic mock-agent mode (USE_MOCK_AGENTS=true)"
        >
          <FlaskConical className="h-3.5 w-3.5 text-amber-600" />
          Mock Agents
        </span>
      )}

      <span
        className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700"
        title={
          data.supabase_enabled
            ? 'Supabase PostgreSQL & Storage enabled'
            : 'Local in-memory & temporary disk storage active'
        }
      >
        <Database className="h-3.5 w-3.5 text-slate-500" />
        {data.supabase_enabled ? 'Supabase' : 'Local Dev Store'}
      </span>
    </div>
  )
}
