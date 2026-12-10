import { useQuery } from '@tanstack/react-query'
import { Activity, Database, Layers, Network, RefreshCw } from 'lucide-react'
import { getHealth } from '../health'
import { StatusBadge } from '../components/Ui'

export function HealthPage() {
  const { data, isFetching, isError, refetch } = useQuery({
    queryKey: ['health'],
    queryFn: getHealth,
    retry: false,
    refetchInterval: 30000,
  })
  const state = isError ? undefined : data
  const services = [
    { name: 'Application API', detail: 'FastAPI', icon: Network, available: state ? true : undefined },
    { name: 'Research database', detail: 'PostgreSQL', icon: Database, available: state?.database },
    { name: 'Job broker', detail: 'Redis', icon: Layers, available: state?.queue },
  ]

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">System Health</h1>
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          className="inline-flex items-center gap-1.5 rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
        >
          <RefreshCw size={14} className={isFetching ? 'animate-spin' : ''} />
          Refresh
        </button>
      </div>

      <section
        aria-live="polite"
        className="flex items-center gap-4 rounded-lg border border-slate-200 border-l-4 border-l-sky-700 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
      >
        <Activity size={24} />
        <div>
          <h2 className="text-sm font-semibold">
            {isError
              ? 'API unreachable'
              : !state
                ? 'Checking services…'
                : state.status === 'ready'
                  ? 'All services connected'
                  : 'Services need attention'}
          </h2>
          <p className="text-xs text-slate-500">
            {isError
              ? 'Check that the backend is running, then refresh.'
              : state
                ? `Last checked ${new Date(state.checked_at).toLocaleTimeString()}`
                : 'Waiting for a response from the API.'}
          </p>
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="border-b border-slate-200 px-5 py-3 dark:border-slate-800">
          <h2 className="text-sm font-semibold">Service Connections</h2>
        </div>
        <div className="divide-y divide-slate-100 dark:divide-slate-800">
          {services.map(({ name, detail, icon: Icon, available }) => (
            <div key={name} className="flex items-center justify-between px-5 py-3.5">
              <div className="flex items-center gap-3">
                <Icon size={18} />
                <div>
                  <div className="text-sm font-medium">{name}</div>
                  <div className="text-xs text-slate-500">{detail}</div>
                </div>
              </div>
              <StatusBadge
                status={
                  available === undefined ? 'Unknown' : available ? 'Connected' : 'Unavailable'
                }
              />
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
