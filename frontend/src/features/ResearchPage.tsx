import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, StatusBadge } from '../components/Ui'

const STAGES = [
  'RECEIVED',
  'QUEUED',
  'RESOLVING',
  'RESEARCHING',
  'VERIFYING',
  'SCORING',
  'REPORTING',
  'COMPLETED',
]

export function ResearchPage() {
  const { jobId } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [manualId, setManualId] = useState(jobId ?? '')

  const jobQuery = useQuery({
    queryKey: ['research-job', jobId],
    queryFn: () => api.job(jobId!),
    enabled: Boolean(jobId),
    refetchInterval: 4000,
    retry: false,
  })

  const retryMut = useMutation({
    mutationFn: () => api.retryJob(jobId!),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['research-job', jobId] }),
  })

  const cancelMut = useMutation({
    mutationFn: () => api.cancelJob(jobId!),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['research-job', jobId] }),
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Live Research</h1>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (manualId.trim()) navigate(`/research/${manualId.trim()}`)
          }}
          className="flex gap-2"
        >
          <input
            value={manualId}
            onChange={(e) => setManualId(e.target.value)}
            placeholder="Enter Job UUID…"
            aria-label="Research job ID"
            className="w-72 rounded border border-slate-300 px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
          />
          <button
            type="submit"
            className="rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white dark:bg-sky-700"
          >
            Inspect
          </button>
        </form>
      </div>

      {!jobId ? (
        <EmptyState
          title="Select a research job"
          detail="Choose a job from the Lead Inbox or Overview, or paste a Job UUID above."
        />
      ) : jobQuery.isLoading ? (
        <LoadingSkeleton rows={5} />
      ) : jobQuery.isError ? (
        <ErrorBanner
          message={jobQuery.error.message}
          onRetry={() => void jobQuery.refetch()}
        />
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div>
              <div className="text-xs text-slate-500">Job {jobQuery.data!.id}</div>
              <div className="mt-1 flex items-center gap-2">
                <StatusBadge status={jobQuery.data!.status} />
                <span className="text-xs text-slate-500">
                  Created {new Date(jobQuery.data!.created_at).toLocaleString()}
                </span>
              </div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => retryMut.mutate()}
                disabled={retryMut.isPending}
                className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800"
              >
                Retry Job
              </button>
              <button
                type="button"
                onClick={() => cancelMut.mutate()}
                disabled={cancelMut.isPending}
                className="rounded border border-red-300 bg-red-50 px-3 py-1.5 text-xs font-medium text-red-800 hover:bg-red-100 dark:border-red-900 dark:bg-red-950 dark:text-red-200"
              >
                Cancel Job
              </button>
            </div>
          </div>

          {(retryMut.isError || cancelMut.isError) && (
            <ErrorBanner
              message={retryMut.error?.message || cancelMut.error?.message || 'Action failed'}
            />
          )}

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
            {STAGES.map((stage) => {
              const reached =
                jobQuery.data!.status === stage ||
                jobQuery.data!.events.some((ev) => ev.kind === stage)
              return (
                <div
                  key={stage}
                  className={`rounded border px-2.5 py-2 text-center text-xs font-medium ${
                    reached
                      ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200'
                      : 'border-slate-200 bg-white text-slate-400 dark:border-slate-800 dark:bg-slate-900'
                  }`}
                >
                  {stage}
                </div>
              )
            })}
          </div>

          <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
            <div className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
              <h2 className="text-sm font-semibold">
                Event Timeline ({jobQuery.data!.events.length})
              </h2>
            </div>
            <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
              {jobQuery.data!.events.map((ev) => (
                <li key={ev.id} className="flex items-start justify-between gap-4 px-4 py-2.5">
                  <div>
                    <StatusBadge status={ev.kind} />
                    <span className="ml-2 text-slate-700 dark:text-slate-200">
                      {ev.message}
                    </span>
                  </div>
                  <span className="shrink-0 text-xs text-slate-500">
                    {new Date(ev.created_at).toLocaleTimeString()}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  )
}
