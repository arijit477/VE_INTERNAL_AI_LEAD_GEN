import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'

export function OverviewPage() {
  const overview = useQuery({
    queryKey: ['overview'],
    queryFn: api.overview,
    retry: false,
  })
  const usage = useQuery({
    queryKey: ['provider-usage'],
    queryFn: api.providerUsage,
    retry: false,
  })

  if (overview.isLoading) return <LoadingSkeleton rows={6} />
  if (overview.isError) {
    return (
      <ErrorBanner
        message={`Could not load overview (${overview.error.message}). Set a valid Bearer token above if unauthenticated.`}
        onRetry={() => void overview.refetch()}
      />
    )
  }

  const data = overview.data!
  const maxDaily = Math.max(1, ...data.daily_series.map((d) => d.leads))

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
        <Link
          to="/leads"
          className="rounded-md bg-slate-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-slate-800 dark:bg-sky-700"
        >
          Submit Lead
        </Link>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
        {[
          { label: 'Total Leads', value: data.total_leads },
          { label: 'Completed', value: data.completed },
          { label: 'Pending', value: data.pending },
          { label: 'Needs Review', value: data.needs_review },
          { label: 'High Opportunity', value: data.high_opportunity },
        ].map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
          >
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
              {kpi.label}
            </div>
            <div className="mt-1 text-2xl font-semibold">{kpi.value}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-sm font-semibold">Daily Lead Intake</h2>
          {data.daily_series.length === 0 ? (
            <p className="mt-4 text-xs text-slate-500">No intake activity recorded yet.</p>
          ) : (
            <div className="mt-4 flex h-36 items-end gap-2" role="img" aria-label="Daily lead intake chart">
              {data.daily_series.map((pt) => (
                <div key={pt.day} className="flex flex-1 flex-col items-center gap-1">
                  <span className="text-[11px] font-medium text-slate-600 dark:text-slate-300">
                    {pt.leads}
                  </span>
                  <div
                    className="w-full rounded-t bg-sky-700 dark:bg-sky-500"
                    style={{ height: `${Math.max(8, Math.round((pt.leads / maxDaily) * 96))}px` }}
                    title={`${pt.day}: ${pt.leads} leads`}
                  />
                  <span className="text-[10px] text-slate-500">{pt.day.slice(5)}</span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-sm font-semibold">Quota Snapshot</h2>
          {usage.isError || !usage.data ? (
            <p className="mt-4 text-xs text-slate-500">Quota telemetry unavailable.</p>
          ) : (
            <div className="mt-3 space-y-2 text-sm">
              {usage.data.map((row) => (
                <div
                  key={row.provider}
                  className="flex items-center justify-between border-b border-slate-100 py-1.5 last:border-0 dark:border-slate-800"
                >
                  <span className="font-medium capitalize">{row.provider}</span>
                  <span className="text-xs text-slate-600 dark:text-slate-300">
                    Used {row.used} / {row.monthly_limit} (Remaining {row.remaining})
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="border-b border-slate-200 px-5 py-3 dark:border-slate-800">
          <h2 className="text-sm font-semibold">Recent Research Jobs</h2>
        </div>
        {data.recent_jobs.length === 0 ? (
          <div className="p-5">
            <EmptyState
              title="No research jobs yet"
              detail="Submit a manual lead or send a signed CRM sandbox webhook to start."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/50">
                <tr>
                  <th className="px-4 py-2.5">Company</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Created</th>
                  <th className="px-4 py-2.5">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.recent_jobs.map((job) => (
                  <tr key={job.job_id}>
                    <td className="px-4 py-2.5 font-medium">{job.company_name}</td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={job.status} />
                    </td>
                    <td className="px-4 py-2.5 text-xs text-slate-500">
                      {new Date(job.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-2.5 text-xs space-x-3">
                      <Link
                        to={`/research/${job.job_id}`}
                        className="font-medium text-sky-700 hover:underline dark:text-sky-400"
                      >
                        Live Research
                      </Link>
                      <Link
                        to={`/companies/${job.company_id}`}
                        className="font-medium text-slate-700 hover:underline dark:text-slate-300"
                      >
                        Intelligence
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
