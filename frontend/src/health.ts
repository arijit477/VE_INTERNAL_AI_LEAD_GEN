export interface Health {
  status: 'ready' | 'degraded'
  database: boolean
  queue: boolean
  checked_at: string
}

export function parseHealth(value: unknown): Health {
  if (typeof value !== 'object' || !value || !('status' in value) ||
      (value.status !== 'ready' && value.status !== 'degraded') ||
      !('database' in value) || typeof value.database !== 'boolean' ||
      !('queue' in value) || typeof value.queue !== 'boolean' ||
      !('checked_at' in value) || typeof value.checked_at !== 'string' ||
      !Number.isFinite(Date.parse(value.checked_at))) throw new Error('Invalid status response')
  return {status: value.status, database: value.database, queue: value.queue, checked_at: value.checked_at}
}

const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '').replace(
  /\/$/,
  ''
)

export async function getHealth(): Promise<Health> {
  const response = await fetch(`${API_BASE}/api/v1/health/ready`, {
    signal: AbortSignal.timeout(7000),
  })
  if (!response.ok && response.status !== 503) throw new Error('API unavailable')
  return parseHealth(await response.json())
}
