import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'

export function OpportunitiesPage() {
  const query = useQuery({
    queryKey: ['opportunities'],
    queryFn: api.opportunities,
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
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Sales Opportunities</h1>
        <p className="mt-1 text-xs text-slate-500">
          Explicit inquiry needs and inferred VE service hypotheses remain separate from credibility scores.
        </p>
      </div>
      {(query.data ?? []).length === 0 ? (
        <EmptyState
          title="No opportunities yet"
          detail="Completed investigations will surface VE service-fit opportunities here."
        />
      ) : (
        <div className="space-y-3">
          {query.data!.map((opp) => (
            <div
              key={opp.id}
              className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <Link
                    to={`/companies/${opp.company_id}`}
                    className="text-xs font-medium text-sky-700 hover:underline dark:text-sky-400"
                  >
                    {opp.company_name ?? opp.company_id}
                  </Link>
                  <h2 className="text-sm font-semibold">{opp.service_name}</h2>
                </div>
                <div className="flex gap-1.5">
                  <StatusBadge status={opp.is_explicit_need ? 'Explicit Need' : 'Hypothesis'} />
                  <StatusBadge status={opp.priority} />
                </div>
              </div>
              <p className="mt-2 text-xs text-slate-700 dark:text-slate-300">{opp.rationale}</p>
              {opp.discovery_questions.length > 0 && (
                <div className="mt-2 text-xs text-slate-600 dark:text-slate-400">
                  <strong>Discovery:</strong> {opp.discovery_questions.join(' ')}
                </div>
              )}
              <div className="mt-1 text-[11px] text-slate-500">{opp.uncertainty}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
