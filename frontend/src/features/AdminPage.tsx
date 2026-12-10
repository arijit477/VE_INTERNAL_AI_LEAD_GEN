import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'

export function AdminPage() {
  const query = useQuery({
    queryKey: ['admin-overview'],
    queryFn: api.adminOverview,
    retry: false,
  })

  if (query.isLoading) return <LoadingSkeleton rows={6} />
  if (query.isError) {
    return (
      <ErrorBanner
        message={`Admin view requires admin or analyst role (${query.error.message}).`}
        onRetry={() => void query.refetch()}
      />
    )
  }

  const data = query.data!
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Administration</h1>

      <section className="rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="text-sm font-semibold">Runtime & Sandbox Configuration</h2>
        <div className="mt-3 grid gap-2 text-xs sm:grid-cols-2 md:grid-cols-3">
          <div>Free-only mode: <strong>{String(data.config.free_only)}</strong></div>
          <div>LLM provider: <strong>{data.config.llm_provider}</strong></div>
          <div>Ollama model: <strong>{data.config.ollama_model ?? 'None'}</strong></div>
          <div>Search credits/job: <strong>{data.config.search_credits_per_job}</strong></div>
          <div>Companies House key: <strong>{data.config.companies_house_configured ? 'Configured' : 'Not set'}</strong></div>
          <div>CRM sandbox webhook: <strong>{data.config.crm_sandbox_configured ? 'Configured' : 'Not set'}</strong></div>
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <h2 className="text-sm font-semibold">Users & Roles ({data.users.length})</h2>
        </div>
        <div className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {data.users.map((u) => (
            <div key={u.id} className="flex items-center justify-between px-4 py-2.5">
              <span className="font-medium">{u.username}</span>
              <div className="flex items-center gap-2">
                <StatusBadge status={u.role} />
                <StatusBadge status={u.active ? 'ok' : 'unavailable'} />
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <h2 className="text-sm font-semibold">
            VE Service Catalogue ({data.service_catalogue.length})
          </h2>
        </div>
        <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
          {data.service_catalogue.map((svc) => (
            <div key={svc.slug} className="flex items-center justify-between px-4 py-2.5">
              <div>
                <div className="font-medium text-sm">{svc.name}</div>
                <div className="text-slate-500">{svc.description}</div>
              </div>
              <StatusBadge status={svc.active ? 'ok' : 'unavailable'} />
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
