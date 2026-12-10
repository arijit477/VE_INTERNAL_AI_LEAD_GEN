import type {
  Actor,
  AdminOverview,
  CompanyIntelligence,
  CompanySummary,
  Lead,
  LeadSubmission,
  OpportunityRecord,
  OverviewMetrics,
  ProviderUsageRow,
  ReportSummary,
  ResearchJob,
  RiskFlagRecord,
} from '../types/api'

const TOKEN_KEY = 've_api_token'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? ''
}

export function setToken(token: string): void {
  if (token.trim()) {
    localStorage.setItem(TOKEN_KEY, token.trim())
  } else {
    localStorage.removeItem(TOKEN_KEY)
  }
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getToken()
  const headers = new Headers(init?.headers)
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (init?.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const resp = await fetch(`/api/v1${path}`, {
    ...init,
    headers,
    signal: init?.signal ?? AbortSignal.timeout(10000),
  })
  if (!resp.ok) {
    let detail = resp.statusText
    try {
      const body = (await resp.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(resp.status, detail || `HTTP ${resp.status}`)
  }
  return (await resp.json()) as T
}

export async function downloadAuthenticated(
  path: string,
  filename: string
): Promise<void> {
  const token = getToken()
  const resp = await fetch(`/api/v1${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (!resp.ok) {
    throw new ApiError(resp.status, `Download failed (${resp.status})`)
  }
  const blob = await resp.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

export const api = {
  me: () => apiFetch<Actor>('/auth/me'),
  overview: () => apiFetch<OverviewMetrics>('/analytics/overview'),
  leads: (offset = 0, limit = 50) =>
    apiFetch<Lead[]>(`/leads?offset=${offset}&limit=${limit}`),
  submitLead: (lead: LeadSubmission) =>
    apiFetch<{ lead_id: string; job_id: string; company_id: string }>('/leads', {
      method: 'POST',
      body: JSON.stringify(lead),
    }),
  job: (jobId: string) => apiFetch<ResearchJob>(`/research/${jobId}`),
  retryJob: (jobId: string) =>
    apiFetch<{ job_id: string; status: string }>(`/research/${jobId}/retry`, {
      method: 'POST',
    }),
  cancelJob: (jobId: string) =>
    apiFetch<{ job_id: string; status: string }>(`/research/${jobId}/cancel`, {
      method: 'POST',
    }),
  companies: () => apiFetch<CompanySummary[]>('/companies'),
  companyIntelligence: (companyId: string) =>
    apiFetch<CompanyIntelligence>(`/companies/${companyId}/intelligence`),
  riskFlags: (severity?: string, status?: string) => {
    const params = new URLSearchParams()
    if (severity) params.set('severity', severity)
    if (status) params.set('status', status)
    const q = params.toString()
    return apiFetch<RiskFlagRecord[]>(`/risk/flags${q ? `?${q}` : ''}`)
  },
  resolveRiskFlag: (flagId: string, resolution_status: 'open' | 'resolved' | 'dismissed') =>
    apiFetch<{ id: string; resolution_status: string }>(
      `/risk/flags/${flagId}/resolve`,
      {
        method: 'POST',
        body: JSON.stringify({ resolution_status }),
      }
    ),
  opportunities: () => apiFetch<OpportunityRecord[]>('/opportunities'),
  reports: () => apiFetch<ReportSummary[]>('/reports'),
  providerUsage: () => apiFetch<ProviderUsageRow[]>('/providers/usage'),
  adminOverview: () => apiFetch<AdminOverview>('/admin/overview'),
}
