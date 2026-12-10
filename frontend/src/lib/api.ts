import type {
  Actor,
  AdminOverview,
  AuthSession,
  AuthStatus,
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
const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '').replace(
  /\/$/,
  ''
)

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
  const resp = await fetch(`${API_BASE}/api/v1${path}`, {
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
  const resp = await fetch(`${API_BASE}/api/v1${path}`, {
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

export async function fetchAuthenticatedText(path: string): Promise<string> {
  const token = getToken()
  const resp = await fetch(`${API_BASE}/api/v1${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    signal: AbortSignal.timeout(10000),
  })
  if (!resp.ok) {
    throw new ApiError(resp.status, `Request failed (${resp.status})`)
  }
  return await resp.text()
}

export interface StreamedEvent {
  id: number
  kind: string
  message: string
  created_at: string
}

export async function streamResearchEvents(
  jobId: string,
  lastEventId: number,
  onEvent: (ev: StreamedEvent) => void,
  signal: AbortSignal
): Promise<void> {
  const token = getToken()
  const headers: Record<string, string> = {}
  if (token) headers.Authorization = `Bearer ${token}`
  if (lastEventId > 0) headers['Last-Event-ID'] = String(lastEventId)

  const resp = await fetch(`${API_BASE}/api/v1/research/${jobId}/events`, {
    headers,
    signal,
  })
  if (!resp.ok || !resp.body) {
    throw new ApiError(resp.status, `SSE stream failed (${resp.status})`)
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop() ?? ''
    for (const block of blocks) {
      const dataLine = block
        .split('\n')
        .find((line) => line.startsWith('data: '))
      if (!dataLine) continue
      try {
        const parsed = JSON.parse(dataLine.slice(6)) as StreamedEvent
        onEvent(parsed)
      } catch {
        // ignore malformed chunk
      }
    }
  }
}

export const api = {
  authStatus: () => apiFetch<AuthStatus>('/auth/status'),
  bootstrap: (username: string, password: string) =>
    apiFetch<AuthSession>('/auth/bootstrap', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  login: (username: string, password: string) =>
    apiFetch<AuthSession>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () =>
    apiFetch<{ status: string }>('/auth/logout', {
      method: 'POST',
    }),
  createUser: (username: string, password: string, role: string) =>
    apiFetch<{ id: string; username: string; role: string }>('/admin/users', {
      method: 'POST',
      body: JSON.stringify({ username, password, role }),
    }),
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
