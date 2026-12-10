import type { ReactNode } from 'react'

export function StatusBadge({ status }: { status: string }) {
  const norm = status.toLowerCase()
  let cls = 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300'
  if (
    ['completed', 'found', 'ok', 'connected', 'priority_lead', 'resolved', 'healthy'].includes(
      norm
    )
  ) {
    cls = 'bg-emerald-50 text-emerald-800 border border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800'
  } else if (
    ['needs_review', 'partial', 'ambiguous', 'review', 'medium', 'high'].includes(norm)
  ) {
    cls = 'bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800'
  } else if (
    ['failed', 'critical', 'escalation', 'unavailable', 'blocked'].includes(norm)
  ) {
    cls = 'bg-red-50 text-red-800 border border-red-200 dark:bg-red-950 dark:text-red-300 dark:border-red-800'
  }
  return (
    <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ${cls}`}>
      {status}
    </span>
  )
}

export function ScoreCard({
  label,
  value,
  subtitle,
}: {
  label: string
  value: number | null | undefined
  subtitle: string
}) {
  const pct =
    value === null || value === undefined ? 0 : Math.max(0, Math.min(100, value))
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
        {label}
      </div>
      <div className="tabular-nums mt-1 text-2xl font-semibold text-slate-900 dark:text-slate-100">
        {value === null || value === undefined ? 'Unknown' : `${value}/100`}
      </div>
      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
        <div
          className="h-full rounded-full bg-sky-700 dark:bg-sky-500"
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="mt-1.5 text-xs text-slate-500 dark:text-slate-400">{subtitle}</div>
    </div>
  )
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div
      role="alert"
      className="flex items-center justify-between gap-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200"
    >
      <span>{message}</span>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-800 hover:bg-red-100 dark:border-red-800 dark:bg-red-900 dark:text-red-100"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function EmptyState({
  title,
  detail,
  action,
}: {
  title: string
  detail: string
  action?: ReactNode
}) {
  return (
    <div className="rounded-lg border border-dashed border-slate-300 bg-white p-8 text-center dark:border-slate-700 dark:bg-slate-900">
      <p className="text-sm font-medium text-slate-900 dark:text-slate-100">{title}</p>
      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{detail}</p>
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  )
}

export function LoadingSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="h-10 animate-pulse rounded bg-slate-200 dark:bg-slate-800"
        />
      ))}
    </div>
  )
}
