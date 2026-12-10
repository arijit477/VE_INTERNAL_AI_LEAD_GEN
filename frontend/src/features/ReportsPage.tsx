import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api, downloadAuthenticated } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'

export function ReportsPage() {
  const query = useQuery({
    queryKey: ['reports'],
    queryFn: api.reports,
    retry: false,
  })

  if (query.isLoading) return <LoadingSkeleton rows={4} />
  if (query.isError) {
    return (
      <ErrorBanner message={query.error.message} onRetry={() => void query.refetch()} />
    )
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Report Centre</h1>
      {(query.data ?? []).length === 0 ? (
        <EmptyState
          title="No reports generated"
          detail="Completed research jobs produce versioned JSON, Markdown, and PDF reports."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/50">
              <tr>
                <th className="px-4 py-2.5">Company</th>
                <th className="px-4 py-2.5">Version</th>
                <th className="px-4 py-2.5">Routing</th>
                <th className="px-4 py-2.5">Scores (V / R / O)</th>
                <th className="px-4 py-2.5">Generated</th>
                <th className="px-4 py-2.5">Export</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {query.data!.map((rep) => (
                <tr key={rep.id}>
                  <td className="px-4 py-2.5 font-medium">
                    <Link
                      to={`/companies/${rep.company_id}`}
                      className="text-sky-700 hover:underline dark:text-sky-400"
                    >
                      {rep.company_name}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-xs">v{rep.version}</td>
                  <td className="px-4 py-2.5">
                    <StatusBadge status={rep.routing} />
                  </td>
                  <td className="px-4 py-2.5 text-xs">
                    {rep.verification_score ?? '—'} / {rep.risk_score ?? '—'} /{' '}
                    {rep.opportunity_score ?? '—'}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-slate-500">
                    {new Date(rep.created_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-2.5 text-xs space-x-2">
                    <button
                      type="button"
                      onClick={() =>
                        void downloadAuthenticated(
                          `/reports/${rep.id}/pdf`,
                          `${rep.company_name}-v${rep.version}.pdf`
                        )
                      }
                      className="font-medium text-sky-700 hover:underline dark:text-sky-400"
                    >
                      PDF
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void downloadAuthenticated(
                          `/reports/${rep.id}/markdown`,
                          `${rep.company_name}-v${rep.version}.md`
                        )
                      }
                      className="font-medium text-slate-700 hover:underline dark:text-slate-300"
                    >
                      MD
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void downloadAuthenticated(
                          `/reports/${rep.id}`,
                          `${rep.company_name}-v${rep.version}.json`
                        )
                      }
                      className="font-medium text-slate-700 hover:underline dark:text-slate-300"
                    >
                      JSON
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
