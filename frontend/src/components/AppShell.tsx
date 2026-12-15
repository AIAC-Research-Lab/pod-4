import { FilePlus2, LayoutDashboard, ListFilter, ShieldCheck } from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'
import { HealthStatusBadge } from './HealthStatusBadge'

function navLinkClass({ isActive }: { isActive: boolean }): string {
  return `inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
    isActive
      ? 'bg-sky-900 text-white shadow-xs'
      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
  }`
}

export function AppShell() {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
          <div className="flex items-center gap-6">
            <NavLink to="/" className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-sky-900 text-white shadow-xs">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <div className="text-sm font-semibold tracking-tight text-slate-900">
                  MediClaim AI
                </div>
                <div className="text-[11px] font-medium text-slate-500">
                  Reviewer Assessment Workbench
                </div>
              </div>
            </NavLink>

            <nav className="flex items-center gap-1.5" aria-label="Primary">
              <NavLink to="/" end className={navLinkClass}>
                <LayoutDashboard className="h-4 w-4" />
                Dashboard
              </NavLink>
              <NavLink to="/claims" end className={navLinkClass}>
                <ListFilter className="h-4 w-4" />
                Claims Queue
              </NavLink>
              <NavLink to="/claims/new" className={navLinkClass}>
                <FilePlus2 className="h-4 w-4" />
                New Claim
              </NavLink>
            </nav>
          </div>

          <HealthStatusBadge />
        </div>

        <div className="border-t border-sky-100 bg-sky-50/80">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-1.5 text-xs text-sky-950 sm:px-6 lg:px-8">
            <span className="font-medium">
              Advisory Human-in-the-Loop Platform — MediClaim AI never
              autonomously approves/rejects claims or declares fraud.
            </span>
            <span className="rounded bg-sky-100 px-2 py-0.5 font-semibold text-sky-900">
              Synthetic Data Only
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
        <Outlet />
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs text-slate-500 sm:px-6 lg:px-8">
          <span>MediClaim AI Frontend · Phase 1 Foundation</span>
          <span>
            Financial calculations &amp; coverage decisions remain strictly
            server-side and human-reviewed.
          </span>
        </div>
      </footer>
    </div>
  )
}
