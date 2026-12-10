import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import { ErrorBanner, LoadingSkeleton, Spinner, StatusBadge } from '../components/Ui'
import { useToast } from '../components/Toast'

export function AdminPage() {
  const qc = useQueryClient()
  const { notify } = useToast()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('sales')

  const query = useQuery({
    queryKey: ['admin-overview'],
    queryFn: api.adminOverview,
    retry: false,
  })

  const createMut = useMutation({
    mutationFn: () => api.createUser(username.trim(), password, role),
    onSuccess: (res) => {
      setUsername('')
      setPassword('')
      notify(`Created user ${res.username} (${res.role})`, 'success')
      void qc.invalidateQueries({ queryKey: ['admin-overview'] })
    },
    onError: (err) => notify(err.message, 'error'),
  })

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!username.trim() || password.length < 8) return
    createMut.mutate()
  }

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

      <section className="rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="text-sm font-semibold">Add Team Member</h2>
        <form onSubmit={onSubmit} className="mt-3 grid gap-3 sm:grid-cols-4">
          <input
            required
            minLength={2}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Username"
            aria-label="New username"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password (min 8 chars)"
            aria-label="New user password"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <select
            value={role}
            onChange={(e) => setRole(e.target.value)}
            aria-label="New user role"
            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
          >
            <option value="sales">sales</option>
            <option value="analyst">analyst</option>
            <option value="read-only">read-only</option>
            <option value="admin">admin</option>
          </select>
          <button
            type="submit"
            disabled={createMut.isPending}
            className="inline-flex items-center justify-center gap-1.5 rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-sky-700"
          >
            {createMut.isPending && <Spinner size={14} />}
            Create User
          </button>
        </form>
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
