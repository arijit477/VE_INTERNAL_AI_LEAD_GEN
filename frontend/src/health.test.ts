import { describe, expect, it } from 'vitest'
import { parseHealth } from './health'
describe('service health', () => {
  it('preserves partial readiness', () => {
    const value = {status:'degraded', database:true, queue:false, checked_at:'2026-12-10T00:00:00Z'}
    expect(parseHealth(value)).toEqual(value)
  })
  it('rejects malformed responses', () => expect(() => parseHealth({})).toThrow())
})
