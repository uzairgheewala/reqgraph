import type {
  AuditReplayResult,
  AuditResult,
  Compilation,
  Evaluation,
  ProgramSolveResult,
  ProgramSolverComparison,
  SolverBackend
} from './types'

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

function semanticBody(
  source: string,
  evidence: unknown,
  policies: unknown,
  exceptions: unknown,
  context: unknown
) {
  return { source, format: 'yaml', evidence, policies, exceptions, context }
}

export const api = {
  compile: (source: string) => post<Compilation>('/api/compiler/compile', { source, format: 'yaml' }),
  evaluate: (source: string, evidence: unknown, policies: unknown, exceptions: unknown, context: unknown) =>
    post<Evaluation>('/api/evaluate', semanticBody(source, evidence, policies, exceptions, context)),
  solve: (
    source: string,
    evidence: unknown,
    policies: unknown,
    exceptions: unknown,
    context: unknown,
    backend: SolverBackend
  ) => post<ProgramSolveResult>('/api/solvers/run', {
    ...semanticBody(source, evidence, policies, exceptions, context), backend
  }),
  compare: (source: string, evidence: unknown, policies: unknown, exceptions: unknown, context: unknown) =>
    post<ProgramSolverComparison>('/api/solvers/compare', semanticBody(source, evidence, policies, exceptions, context)),
  audit: (
    source: string,
    evidence: unknown,
    policies: unknown,
    exceptions: unknown,
    context: unknown,
    backend: SolverBackend
  ) => post<AuditResult>('/api/audits/run', {
    ...semanticBody(source, evidence, policies, exceptions, context), backend
  }),
  replay: (
    certificate: unknown,
    source: string,
    evidence: unknown,
    policies: unknown,
    exceptions: unknown,
    backend: SolverBackend
  ) => post<AuditReplayResult>('/api/audits/replay', {
    certificate, source, format: 'yaml', evidence, policies, exceptions, backend
  })
}
