import { afterEach, describe, expect, it, vi } from 'vitest'

import { fetchJson } from './client'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchJson', () => {
  it('throws an operator-friendly message on 502', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 502,
        statusText: 'Bad Gateway',
        json: async () => ({}),
      }),
    )
    await expect(fetchJson('/api/health')).rejects.toThrow(/Cannot reach the API/)
  })

  it('throws an operator-friendly message on 503', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        statusText: 'Service Unavailable',
        json: async () => ({}),
      }),
    )
    await expect(fetchJson('/api/health')).rejects.toThrow(/Cannot reach the API/)
  })

  it('prefers string detail from error JSON bodies', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 400,
        statusText: 'Bad Request',
        json: async () => ({ detail: 'Invalid repo root' }),
      }),
    )
    await expect(fetchJson('/api/dashboard/repos')).rejects.toThrow('Invalid repo root')
  })

  it('stringifies array detail payloads', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        statusText: 'Unprocessable Entity',
        json: async () => ({ detail: [{ msg: 'bad' }] }),
      }),
    )
    await expect(fetchJson('/api/x')).rejects.toThrow('[{"msg":"bad"}]')
  })
})
