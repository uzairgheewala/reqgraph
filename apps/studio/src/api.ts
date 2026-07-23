import type {
  AuditReplayResult,
  AuditResult,
  Compilation,
  Evaluation,
  ProgramSolveResult,
  ProgramSolverComparison,
  SolverBackend,
  ScenarioSpec,
  ScenarioExecution,
  CoverageLedger,
  CoveragePlan,
  BoundedUniverseResult,
  ShrinkResult,
  BenchmarkReport,
  CompatibilityManifest,
  ExecutionJob,
  ExecutionArtifact
} from './types'

async function get<T>(path: string): Promise<T> {
  const response = await fetch(path)
  const data = await response.json()
  if (!response.ok) throw new Error(data.error ?? `Request failed: ${response.status}`)
  return data as T
}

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
  }),
  scenarioCorpus: () => get<{ scenarios: ScenarioSpec[] }>('/api/scenarios/corpus'),
  runScenario: (scenario: ScenarioSpec) => post<ScenarioExecution>('/api/scenarios/run', { scenario }),
  generateScenario: (generator: Record<string, unknown>) => post<ScenarioSpec>('/api/scenarios/generate', { generator }),
  transformScenario: (scenario: ScenarioSpec, transformation: Record<string, unknown>) =>
    post<ScenarioSpec>('/api/scenarios/transform', { scenario, transformation }),
  shrinkScenario: (scenario: ScenarioSpec, failureKind: 'expectation' | 'differential' = 'expectation') =>
    post<ShrinkResult>('/api/scenarios/shrink', { scenario, failure_kind: failureKind, max_iterations: 120 }),
  scenarioDiff: (left: ScenarioSpec, right: ScenarioSpec) =>
    post<Record<string, unknown>>('/api/scenarios/diff', { left, right }),
  coverageLedger: (scenarios: ScenarioSpec[]) => post<CoverageLedger>('/api/coverage/ledger', { scenarios }),
  coveragePlan: (scenarios: ScenarioSpec[]) => post<CoveragePlan>('/api/coverage/plan', { scenarios }),
  enumerateUniverse: (spec: Record<string, unknown>) =>
    post<BoundedUniverseResult>('/api/universe/enumerate', { spec }),
  runBenchmark: (spec: Record<string, unknown>) =>
    post<BenchmarkReport>('/api/benchmarks/run', { spec }),
  compatibilityManifest: () => get<CompatibilityManifest>('/api/compatibility/manifest'),
  submitOperation: (kind: string, payload: Record<string, unknown>, idempotencyKey?: string) =>
    post<ExecutionJob>('/api/operations/submit', { kind, payload, idempotency_key: idempotencyKey }),
  listOperations: () => get<{ jobs: ExecutionJob[] }>('/api/operations'),
  operation: (jobId: string) => get<ExecutionJob>(`/api/operations/${jobId}`),
  cancelOperation: (jobId: string) => post<ExecutionJob>(`/api/operations/${jobId}/cancel`, {}),
  operationArtifacts: (jobId: string) =>
    get<{ artifacts: ExecutionArtifact[] }>(`/api/operations/${jobId}/artifacts`)
}
