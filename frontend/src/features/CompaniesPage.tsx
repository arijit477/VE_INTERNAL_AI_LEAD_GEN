import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'

export function CompaniesPage({ searchQuery }: { searchQuery: string }) {
  const query = useQuery({
    queryKey: ['companies'],
    queryFn: api.companies,
    retry: false,
  })

  if (query.isLoading) return <LoadingSkeleton rows={5} />
  if (query.isError) {
    return (
      <ErrorBanner
        message={query.error.message}
        onRetry={() => void query.refetch()}
      />
    )
  }

  const q = searchQuery.toLowerCase()
  const rows = (query.data ?? []).filter(
    (c) =>
      !q ||
      c.name.toLowerCase().includes(q) ||
      (c.domain ?? '').toLowerCase().includes(q)
  )

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Company Directory</h1>
      {rows.length === 0 ? (
        <EmptyState
          title="No companies found"
          detail="Companies appear here after lead ingestion."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/50">
              <tr>
                <th className="px-4 py-2.5">Company</th>
                <th className="px-4 py-2.5">Domain</th>
                <th className="px-4 py-2.5">Country</th>
                <th className="px-4 py-2.5">Verification</th>
                <th className="px-4 py-2.5">Risk</th>
                <th className="px-4 py-2.5">Opportunity</th>
                <th className="px-4 py-2.5">Routing</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {rows.map((c) => (
                <tr key={c.id}>
                  <td className="px-4 py-2.5 font-medium">
                    <Link
                      to={`/companies/${c.id}`}
                      className="text-sky-700 hover:underline dark:text-sky-400"
                    >
                      {c.name}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-xs">{c.domain ?? '—'}</td>
                  <td className="px-4 py-2.5 text-xs">{c.country ?? '—'}</td>
                  <td className="px-4 py-2.5 text-xs">
                    {c.latest_verification_score ?? 'Unknown'}
                  </td>
                  <td className="px-4 py-2.5 text-xs">
                    {c.latest_risk_score ?? 'Unknown'}
                  </td>
                  <td className="px-4 py-2.5 text-xs">
                    {c.latest_opportunity_score ?? 'Unknown'}
                  </td>
                  <td className="px-4 py-2.5">
                    {c.latest_routing ? <StatusBadge status={c.latest_routing} /> : '—'}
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
