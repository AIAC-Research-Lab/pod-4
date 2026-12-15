import type { AssessmentReport } from '../types/api'
import { formatMonetaryString } from '../utils/formatters'

interface ExpenseLine {
  label: string
  amount?: string
}

function readExpenseLines(value: unknown): ExpenseLine[] {
  if (Array.isArray(value)) {
    return value.flatMap((item, index) => {
      if (typeof item === 'string') {
        return [{ label: item }]
      }
      if (typeof item !== 'object' || item === null) {
        return []
      }
      const record = item as Record<string, unknown>
      const label =
        (typeof record.category === 'string' && record.category) ||
        (typeof record.name === 'string' && record.name) ||
        (typeof record.reason === 'string' && record.reason) ||
        `Item ${index + 1}`
      return [
        {
          label,
          amount: typeof record.amount === 'string' ? record.amount : undefined,
        },
      ]
    })
  }

  if (typeof value !== 'object' || value === null) {
    return []
  }

  return Object.entries(value as Record<string, unknown>).flatMap(
    ([label, amount]) =>
      typeof amount === 'string' ? [{ label, amount }] : [],
  )
}

export function ExpenseSummary({
  claimedAmount,
  currency,
  report,
}: {
  claimedAmount: string
  currency: string
  report?: AssessmentReport
}) {
  const breakdown = report?.expense_breakdown ?? {}
  const categoryValue =
    breakdown.category_breakdown ?? breakdown.categories ?? null
  const deductions = readExpenseLines(breakdown.deductions)
  const categories = readExpenseLines(categoryValue)

  return (
    <section
      aria-labelledby="expense-summary-title"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div>
        <h2
          id="expense-summary-title"
          className="text-base font-semibold text-slate-900"
        >
          Expense Summary
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          Financial figures are displayed as supplied; no frontend calculations
          are performed.
        </p>
      </div>

      <dl className="mt-4 grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
          <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Total claimed amount
          </dt>
          <dd className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
            {formatMonetaryString(
              report?.claimed_amount ?? claimedAmount,
              report?.currency ?? currency,
            )}
          </dd>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
          <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Provisional eligible amount
          </dt>
          <dd className="mt-1 text-lg font-semibold tabular-nums text-slate-900">
            {report?.provisional_eligible_amount
              ? formatMonetaryString(
                  report.provisional_eligible_amount,
                  report.currency,
                )
              : 'Not supplied / not calculated'}
          </dd>
        </div>
      </dl>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-800">
            Category breakdown
          </h3>
          {categories.length > 0 ? (
            <ul className="mt-2 divide-y divide-slate-100 rounded-lg border border-slate-200">
              {categories.map((line, index) => (
                <li
                  key={`${line.label}-${index}`}
                  className="flex items-center justify-between gap-3 px-3 py-2 text-sm"
                >
                  <span className="text-slate-700">{line.label}</span>
                  <span className="shrink-0 font-medium tabular-nums text-slate-900">
                    {line.amount
                      ? formatMonetaryString(line.amount, report?.currency ?? currency)
                      : 'Amount not supplied'}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-500">
              No category breakdown supplied.
            </p>
          )}
        </div>

        <div>
          <h3 className="text-sm font-semibold text-slate-800">Deductions</h3>
          {deductions.length > 0 ? (
            <ul className="mt-2 divide-y divide-slate-100 rounded-lg border border-slate-200">
              {deductions.map((line, index) => (
                <li
                  key={`${line.label}-${index}`}
                  className="flex items-center justify-between gap-3 px-3 py-2 text-sm"
                >
                  <span className="text-slate-700">{line.label}</span>
                  <span className="shrink-0 font-medium tabular-nums text-slate-900">
                    {line.amount
                      ? formatMonetaryString(line.amount, report?.currency ?? currency)
                      : 'Amount not supplied'}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-500">
              No deductions supplied.
            </p>
          )}
        </div>
      </div>
    </section>
  )
}
