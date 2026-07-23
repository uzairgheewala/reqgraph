import type { Compilation, Evaluation, ProgramSolveResult, ProgramSolverComparison, SolverBackend } from './types'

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

function semanticBody(source: string, evidence: unknown, policies: unknown) {
  return { source, format: 'yaml', evidence, policies }
}

export const api = {
  compile: (source: string) => post<Compilation>('/api/compiler/compile', { source, format: 'yaml' }),
  evaluate: (source: string, evidence: unknown, policies: unknown) =>
    post<Evaluation>('/api/evaluate', semanticBody(source, evidence, policies)),
  solve: (source: string, evidence: unknown, policies: unknown, backend: SolverBackend) =>
    post<ProgramSolveResult>('/api/solvers/run', { ...semanticBody(source, evidence, policies), backend }),
  compare: (source: string, evidence: unknown, policies: unknown) =>
    post<ProgramSolverComparison>('/api/solvers/compare', semanticBody(source, evidence, policies))
}
