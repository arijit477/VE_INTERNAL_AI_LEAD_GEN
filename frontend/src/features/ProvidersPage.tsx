import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'

export function ProvidersPage() {
  const query = useQuery({
    queryKey: ['provider-usage'],
    queryFn: api.providerUsage,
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
      <h1 className="text-2xl font-semibold tracking-tight">Provider Monitoring</h1>
      {(query.data ?? []).length === 0 ? (
        <EmptyState title="No provider metrics" detail="Provider usage appears after runs." />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/50">
              <tr>
                <th className="px-4 py-2.5">Provider</th>
                <th className="px-4 py-2.5">Allowance</th>
                <th className="px-4 py-2.5">Used</th>
                <th className="px-4 py-2.5">Reserved</th>
                <th className="px-4 py-2.5">Remaining</th>
                <th className="px-4 py-2.5">Cache Hits</th>
                <th className="px-4 py-2.5">429s</th>
                <th className="px-4 py-2.5">Blocked</th>
                <th className="px-4 py-2.5">Health</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {query.data!.map((row) => (
                <tr key={row.provider}>
                  <td className="px-4 py-2.5 font-medium capitalize">{row.provider}</td>
                  <td className="px-4 py-2.5 text-xs">{row.monthly_limit}</td>
                  <td className="px-4 py-2.5 text-xs">{row.used}</td>
                  <td className="px-4 py-2.5 text-xs">{row.reserved}</td>
                  <td className="px-4 py-2.5 text-xs">{row.remaining}</td>
                  <td className="px-4 py-2.5 text-xs">{row.cache_hits}</td>
                  <td className="px-4 py-2.5 text-xs">{row.rate_limits}</td>
                  <td className="px-4 py-2.5 text-xs">{row.blocked}</td>
                  <td className="px-4 py-2.5">
                    <StatusBadge status={row.healthy ? 'healthy' : 'unavailable'} />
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
