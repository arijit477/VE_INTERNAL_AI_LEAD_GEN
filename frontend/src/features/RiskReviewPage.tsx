import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'
import { useToast } from '../components/Toast'

export function RiskReviewPage() {
  const qc = useQueryClient()
  const { notify } = useToast()
  const [severity, setSeverity] = useState('')
  const [status, setStatus] = useState('')

  const query = useQuery({
    queryKey: ['risk-flags', severity, status],
    queryFn: () => api.riskFlags(severity || undefined, status || undefined),
    retry: false,
  })

  const resolveMut = useMutation({
    mutationFn: ({
      id,
      resolution_status,
    }: {
      id: string
      resolution_status: 'open' | 'resolved' | 'dismissed'
    }) => api.resolveRiskFlag(id, resolution_status),
    onSuccess: (res) => {
      notify(`Flag marked ${res.resolution_status}`, 'success')
      void qc.invalidateQueries({ queryKey: ['risk-flags'] })
    },
    onError: (err) => notify(err.message, 'error'),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Risk Review</h1>
        <div className="flex gap-2">
          <select
            aria-label="Filter severity"
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
          >
            <option value="">All severities</option>
            {['critical', 'high', 'medium', 'low', 'info'].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter resolution status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
          >
            <option value="">All statuses</option>
            {['open', 'resolved', 'dismissed'].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
      </div>

      {resolveMut.isError && <ErrorBanner message={resolveMut.error.message} />}

      {query.isLoading ? (
        <LoadingSkeleton rows={4} />
      ) : query.isError ? (
        <ErrorBanner message={query.error.message} onRetry={() => void query.refetch()} />
      ) : (query.data ?? []).length === 0 ? (
        <EmptyState title="No risk flags" detail="No risk flags match the selected filters." />
      ) : (
        <div className="space-y-3">
          {query.data!.map((flag) => (
            <div
              key={flag.id}
              className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <Link
                    to={`/companies/${flag.company_id}`}
                    className="text-xs font-medium text-sky-700 hover:underline dark:text-sky-400"
                  >
                    {flag.company_name ?? flag.company_id}
                  </Link>
                  <h2 className="text-sm font-semibold">{flag.title}</h2>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={flag.severity} />
                  <StatusBadge status={flag.resolution_status} />
                </div>
              </div>
              <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
                {flag.explanation}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Rule {flag.rule_id} · Remediation: {flag.remediation}
              </p>
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  onClick={() =>
                    resolveMut.mutate({ id: flag.id, resolution_status: 'resolved' })
                  }
                  className="rounded border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-800 hover:bg-emerald-100 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
                >
                  Mark Resolved
                </button>
                <button
                  type="button"
                  onClick={() =>
                    resolveMut.mutate({ id: flag.id, resolution_status: 'dismissed' })
                  }
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800"
                >
                  Dismiss
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
