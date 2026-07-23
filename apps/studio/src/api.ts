import type { Compilation, Evaluation } from './types'

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  })
  const data = await response.json()
  if (!response.ok && !data.diagnostics) throw new Error(data.error ?? `Request failed: ${response.status}`)
  return data as T
}

export const api = {
  compile: (source: string) => post<Compilation>('/api/compiler/compile', { source, format: 'yaml' }),
  evaluate: (source: string, evidence: unknown, policies: unknown) => post<Evaluation>('/api/evaluate', { source, format: 'yaml', evidence, policies })
}
