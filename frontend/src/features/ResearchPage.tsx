import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { api, streamResearchEvents, type StreamedEvent } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, Spinner, StatusBadge } from '../components/Ui'
import { useToast } from '../components/Toast'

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

const TERMINAL = new Set([
  'COMPLETED',
  'PARTIAL',
  'NEEDS_REVIEW',
  'FAILED',
  'CANCELLED',
])

export function ResearchPage() {
  const { jobId } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { notify } = useToast()
  const [manualId, setManualId] = useState(jobId ?? '')
  const [streamEvents, setStreamEvents] = useState<StreamedEvent[]>([])
  const [sseActive, setSseActive] = useState(false)

  const jobQuery = useQuery({
    queryKey: ['research-job', jobId],
    queryFn: () => api.job(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  })

  useEffect(() => {
    setStreamEvents([])
  }, [jobId])

  useEffect(() => {
    if (!jobId || !jobQuery.data) return
    if (TERMINAL.has(jobQuery.data.status)) {
      setSseActive(false)
      return
    }
    const controller = new AbortController()
    const initial = jobQuery.data.events
    const lastId = initial.length > 0 ? initial[initial.length - 1].id : 0
    setSseActive(true)
    void streamResearchEvents(
      jobId,
      lastId,
      (ev) => {
        setStreamEvents((prev) =>
          prev.some((x) => x.id === ev.id) ? prev : [...prev, ev]
        )
        if (TERMINAL.has(ev.kind)) {
          setSseActive(false)
          void qc.invalidateQueries({ queryKey: ['research-job', jobId] })
        }
      },
      controller.signal
    ).catch(() => {
      setSseActive(false)
    })
    return () => controller.abort()
  }, [jobId, jobQuery.data, qc])

  const retryMut = useMutation({
    mutationFn: () => api.retryJob(jobId!),
    onSuccess: () => {
      notify('Research job queued for retry', 'success')
      void qc.invalidateQueries({ queryKey: ['research-job', jobId] })
    },
    onError: (err) => notify(err.message, 'error'),
  })

  const cancelMut = useMutation({
    mutationFn: () => api.cancelJob(jobId!),
    onSuccess: () => {
      notify('Research job cancelled', 'info')
      void qc.invalidateQueries({ queryKey: ['research-job', jobId] })
    },
    onError: (err) => notify(err.message, 'error'),
  })

  const mergedEvents = jobQuery.data
    ? [
        ...jobQuery.data.events,
        ...streamEvents.filter(
          (se) => !jobQuery.data!.events.some((je) => je.id === se.id)
        ),
      ]
    : []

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
                {sseActive && (
                  <span className="inline-flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-400">
                    <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
                    SSE Live
                  </span>
                )}
                <span className="tabular-nums text-xs text-slate-500">
                  Created {new Date(jobQuery.data!.created_at).toLocaleString()}
                </span>
              </div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => retryMut.mutate()}
                disabled={retryMut.isPending}
                className="inline-flex items-center gap-1.5 rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800"
              >
                {retryMut.isPending && <Spinner size={12} />}
                Retry Job
              </button>
              <button
                type="button"
                onClick={() => cancelMut.mutate()}
                disabled={cancelMut.isPending}
                className="inline-flex items-center gap-1.5 rounded border border-red-300 bg-red-50 px-3 py-1.5 text-xs font-medium text-red-800 hover:bg-red-100 disabled:opacity-50 dark:border-red-900 dark:bg-red-950 dark:text-red-200"
              >
                {cancelMut.isPending && <Spinner size={12} />}
                Cancel Job
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
            {STAGES.map((stage) => {
              const reached =
                jobQuery.data!.status === stage ||
                mergedEvents.some((ev) => ev.kind === stage)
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
                Event Timeline ({mergedEvents.length})
              </h2>
            </div>
            <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
              {mergedEvents.map((ev) => (
                <li key={ev.id} className="flex items-start justify-between gap-4 px-4 py-2.5">
                  <div>
                    <StatusBadge status={ev.kind} />
                    <span className="ml-2 text-slate-700 dark:text-slate-200">
                      {ev.message}
                    </span>
                  </div>
                  <span className="tabular-nums shrink-0 text-xs text-slate-500">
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
