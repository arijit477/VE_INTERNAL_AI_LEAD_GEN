import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch, getToken, setToken } from './lib/api'

describe('api client', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    const store: Record<string, string> = {}
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => store[k] ?? null,
      setItem: (k: string, v: string) => {
        store[k] = v
      },
      removeItem: (k: string) => {
        delete store[k]
      },
    })
  })

  it('stores and attaches Bearer token on requests', async () => {
    setToken('test-token-123')
    expect(getToken()).toBe('test-token-123')

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ total_leads: 3 }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      })
    )
    vi.stubGlobal('fetch', fetchMock)

    const res = await apiFetch<{ total_leads: number }>('/analytics/overview')
    expect(res.total_leads).toBe(3)
    const headers = fetchMock.mock.calls[0][1].headers as Headers
    expect(headers.get('Authorization')).toBe('Bearer test-token-123')
  })

  it('throws ApiError with status and detail on failure responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: 'Valid access token required' }), {
          status: 401,
          headers: { 'content-type': 'application/json' },
        })
      )
    )
    await expect(apiFetch('/leads')).rejects.toMatchObject({
      status: 401,
      message: 'Valid access token required',
    })
    await expect(apiFetch('/leads')).rejects.toBeInstanceOf(ApiError)
  })
})
