import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { api, downloadAuthenticated } from '../lib/api'
import {
  EmptyState,
  ErrorBanner,
  LoadingSkeleton,
  ScoreCard,
  StatusBadge,
} from '../components/Ui'
import type { EvidenceRecord } from '../types/api'

const TABS = [
  { id: 'website', label: 'Website & Domain' },
  { id: 'legal', label: 'Legal & Registry' },
  { id: 'reputation', label: 'Reputation' },
  { id: 'business', label: 'Business & Claims' },
  { id: 'risk', label: 'Risk Flags' },
  { id: 'opportunities', label: 'VE Opportunities' },
] as const

type TabId = (typeof TABS)[number]['id']

export function CompanyIntelPage() {
  const { companyId } = useParams()
  const [tab, setTab] = useState<TabId>('website')
  const [selectedEvidence, setSelectedEvidence] = useState<EvidenceRecord | null>(
    null
  )

  const query = useQuery({
    queryKey: ['company-intel', companyId],
    queryFn: () => api.companyIntelligence(companyId!),
    enabled: Boolean(companyId),
    retry: false,
  })

  if (query.isLoading) return <LoadingSkeleton rows={6} />
  if (query.isError) {
    return (
      <ErrorBanner
        message={query.error.message}
        onRetry={() => void query.refetch()}
      />
    )
  }

  const data = query.data!
  const sc = data.latest_scorecard
  const report = data.latest_report
  const gaps = sc?.rationale?.coverage_gaps ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{data.company.name}</h1>
          <p className="mt-1 text-xs text-slate-500">
            Domain: {data.company.domain ?? 'None'} · Country:{' '}
            {data.company.country ?? 'Unknown'}
          </p>
        </div>
        {report && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() =>
                void downloadAuthenticated(
                  `/reports/${report.id}/pdf`,
                  `ve-report-${data.company.name}.pdf`
                )
              }
              className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 dark:bg-sky-700"
            >
              Download PDF
            </button>
            <button
              type="button"
              onClick={() =>
                void downloadAuthenticated(
                  `/reports/${report.id}/markdown`,
                  `ve-report-${data.company.name}.md`
                )
              }
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
            >
              Markdown
            </button>
            <button
              type="button"
              onClick={() =>
                void downloadAuthenticated(
                  `/reports/${report.id}`,
                  `ve-report-${data.company.name}.json`
                )
              }
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
            >
              JSON
            </button>
          </div>
        )}
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <ScoreCard
          label="Verification Confidence"
          value={sc?.verification_score}
          subtitle={
            sc ? `Coverage ${Math.round(sc.coverage_ratio * 100)}%` : 'Not scored yet'
          }
        />
        <ScoreCard
          label="Substantiated Risk"
          value={sc?.risk_score}
          subtitle={sc ? `Routing: ${sc.routing}` : 'Not scored yet'}
        />
        <ScoreCard
          label="VE Opportunity"
          value={sc?.opportunity_score}
          subtitle={
            sc?.rationale?.routing_reason ?? 'Separate from credibility judgment'
          }
        />
      </div>

      {gaps.length > 0 && (
        <div
          role="status"
          className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/50 dark:text-amber-200"
        >
          <strong>Coverage gaps:</strong> {gaps.join(' · ')}
        </div>
      )}

      <div className="flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setTab(item.id)}
            className={`border-b-2 px-3 py-2 text-xs font-medium ${
              tab === item.id
                ? 'border-sky-700 text-sky-800 dark:border-sky-400 dark:text-sky-300'
                : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 space-y-4">
          {tab === 'website' && (
            <div className="space-y-2">
              {data.evidence.filter((e) => e.source_type.startsWith('website_')).length === 0 ? (
                <EmptyState title="No website evidence" detail="No crawled website records found." />
              ) : (
                data.evidence
                  .filter((e) => e.source_type.startsWith('website_'))
                  .map((ev) => (
                    <div
                      key={ev.id}
                      className="flex items-center justify-between gap-4 rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900"
                    >
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium">{ev.title}</div>
                        <div className="truncate text-xs text-slate-500">{ev.final_url}</div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <StatusBadge status={ev.access_status} />
                        <button
                          type="button"
                          onClick={() => setSelectedEvidence(ev)}
                          className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-50 dark:border-slate-700"
                        >
                          Inspect
                        </button>
                      </div>
                    </div>
                  ))
              )}
            </div>
          )}

          {tab === 'legal' && (
            <div className="space-y-3">
              {data.registry_records.length === 0 ? (
                <EmptyState title="No registry checks" detail="No legal registry lookups recorded." />
              ) : (
                data.registry_records.map((rec) => (
                  <div
                    key={rec.id}
                    className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-sm">
                        {rec.provider} ({rec.country ?? 'Global'})
                      </span>
                      <StatusBadge status={rec.outcome} />
                    </div>
                    <div className="mt-2 text-xs text-slate-600 dark:text-slate-300 space-y-1">
                      <div>Legal Name: {rec.legal_name ?? '—'}</div>
                      <div>Registration #: {rec.registration_number ?? '—'}</div>
                      <div>Status: {rec.status ?? '—'}</div>
                      <div>Match Confidence: {rec.match_confidence}</div>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {tab === 'reputation' && (
            <div className="space-y-2">
              {data.evidence.filter((e) => e.source_type === 'reputation_mention').length === 0 ? (
                <EmptyState
                  title="No external reputation mentions"
                  detail="Only website-linked profiles or search-limited coverage available."
                />
              ) : (
                data.evidence
                  .filter((e) => e.source_type === 'reputation_mention')
                  .map((ev) => (
                    <div
                      key={ev.id}
                      className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-medium">{ev.title}</span>
                        <button
                          type="button"
                          onClick={() => setSelectedEvidence(ev)}
                          className="rounded border border-slate-300 px-2 py-1 text-xs"
                        >
                          Inspect
                        </button>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">{ev.final_url}</p>
                    </div>
                  ))
              )}
            </div>
          )}

          {tab === 'business' && (
            <div className="space-y-2">
              {data.claims.length === 0 ? (
                <EmptyState title="No extracted claims" detail="Run research to extract claims." />
              ) : (
                data.claims.map((claim) => (
                  <div
                    key={claim.id}
                    className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium">{claim.field}</span>
                      <StatusBadge status={claim.status} />
                    </div>
                    <div className="mt-1 text-xs text-slate-800 dark:text-slate-200">
                      {claim.normalized_value ?? '—'}
                    </div>
                    <div className="mt-1 text-xs text-slate-500">{claim.rationale}</div>
                  </div>
                ))
              )}
            </div>
          )}

          {tab === 'risk' && (
            <div className="space-y-2">
              {data.risk_flags.length === 0 ? (
                <EmptyState title="No risk flags" detail="No risk flags recorded for checked sources." />
              ) : (
                data.risk_flags.map((flag) => (
                  <div
                    key={flag.id}
                    className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium">{flag.title}</span>
                      <StatusBadge status={flag.severity} />
                    </div>
                    <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                      {flag.explanation}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      Remediation: {flag.remediation}
                    </p>
                  </div>
                ))
              )}
            </div>
          )}

          {tab === 'opportunities' && (
            <div className="space-y-2">
              {data.opportunities.length === 0 ? (
                <EmptyState
                  title="No service opportunities"
                  detail="No VE service matches identified from available data."
                />
              ) : (
                data.opportunities.map((opp) => (
                  <div
                    key={opp.id}
                    className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium">{opp.service_name}</span>
                      <div className="flex gap-1.5">
                        <StatusBadge
                          status={opp.is_explicit_need ? 'Explicit Need' : 'Hypothesis'}
                        />
                        <StatusBadge status={opp.priority} />
                      </div>
                    </div>
                    <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                      {opp.rationale}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-500">{opp.uncertainty}</p>
                  </div>
                ))
              )}
            </div>
          )}
        </div>

        <aside className="lg:sticky lg:top-6 lg:self-start rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-sm font-semibold">Evidence Drawer</h2>
          {!selectedEvidence ? (
            <p className="mt-2 text-xs text-slate-500">
              Select &ldquo;Inspect&rdquo; on any evidence item to view its exact URL,
              retrieval timestamp, and bounded excerpt.
            </p>
          ) : (
            <div className="mt-3 space-y-2 text-xs">
              <div>
                <strong>Title:</strong> {selectedEvidence.title}
              </div>
              <div className="break-all">
                <strong>URL:</strong> {selectedEvidence.final_url}
              </div>
              <div>
                <strong>Retrieved:</strong>{' '}
                {new Date(selectedEvidence.retrieval_time).toLocaleString()}
              </div>
              <div>
                <strong>Status:</strong> {selectedEvidence.access_status} (
                {selectedEvidence.quality})
              </div>
              <div className="rounded bg-slate-50 p-2.5 text-slate-700 dark:bg-slate-800 dark:text-slate-200">
                {selectedEvidence.bounded_excerpt || 'No text excerpt captured.'}
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}
