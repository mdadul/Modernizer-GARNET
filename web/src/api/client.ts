import type { ZodType } from 'zod'

/** Raw JSON fetch; throws Error with operator-friendly messages on failure. */
export async function fetchJson(path: string, init?: RequestInit): Promise<unknown> {
  const res = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  const body: unknown = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (res.status === 502 || res.status === 503) {
      throw new Error(
        `Cannot reach the API (${res.status} ${res.statusText}). From the repo root, run ` +
          '`modernize-web` (default http://127.0.0.1:8765). The Vite dev server proxies /api there.',
      )
    }
    const b = body as { detail?: unknown }
    const detail =
      typeof b?.detail === 'string'
        ? b.detail
        : Array.isArray(b?.detail)
          ? JSON.stringify(b.detail)
          : res.statusText
    throw new Error(detail)
  }
  return body
}

export async function fetchJsonParsed<T>(
  path: string,
  schema: ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  const raw = await fetchJson(path, init)
  return schema.parse(raw)
}
