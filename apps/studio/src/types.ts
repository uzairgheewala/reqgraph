export type Diagnostic = {
  code: string
  severity: 'info' | 'warning' | 'error'
  message: string
  source?: { json_path?: string; start?: { line: number; column: number } }
  entity_refs?: string[]
  details?: Record<string, unknown>
}

export type RequirementNode = {
  kind: string
  node_id: string
  label?: string
  course_id?: string
  group_id?: string
  scope_id?: string
  consumption_dimension?: string
  count?: number
  credits?: number
  minimum_gpa?: number
  distinct_by?: 'course' | 'attempt' | 'subject' | 'residency' | 'origin'
  children?: RequirementNode[]
  selector?: RequirementNode
}

export type Program = {
  program_id: string
  version: string
  title: string
  catalog_id?: string
  root: RequirementNode
  courses?: Array<{ course_id: string; title?: string; units?: number; tags?: string[]; subject?: string; number?: string }>
}

export type Compilation = {
  status: 'valid' | 'invalid'
  diagnostics: Diagnostic[]
  normalized_program?: Program
  capabilities?: Record<string, unknown>
  semantic_fingerprint?: string
}

export type CanonicalEvidence = {
  canonical_id: string
  course_id: string
  selected_attempt_ids?: string[]
  status: string
  grade?: string
  units_earned?: number
  residency?: string
  origin?: string
}

export type EligibilityEdge = {
  evidence_id: string
  requirement_id: string
  state: 'eligible' | 'ineligible' | 'unknown'
  facts: Array<{
    predicate: string
    state: string
    message: string
    actual?: unknown
    expected?: unknown
    policy_refs?: string[]
    exception_refs?: string[]
  }>
  policy_refs?: string[]
  exception_refs?: string[]
}

export type EligibilityGraph = {
  evidence: CanonicalEvidence[]
  requirement_ids: string[]
  edges: EligibilityEdge[]
  waived_requirement_ids?: string[]
  effective_policy?: Record<string, unknown>
  temporal_context?: Record<string, unknown>
}

export type ExplanationFact = {
  code: string
  message: string
  entity_refs?: string[]
  rule_refs?: string[]
  exception_refs?: string[]
  details?: Record<string, unknown>
}

export type Outcome = {
  requirement_id: string
  status: string
  satisfied_amount?: number
  required_amount?: number
  remaining_amount?: number
  contributing_evidence?: string[]
  applied_policy_refs?: string[]
  applied_exception_refs?: string[]
  facts?: ExplanationFact[]
  child_outcomes?: Outcome[]
}

export type Evaluation = {
  status: string
  diagnostics: Diagnostic[]
  compilation: Compilation
  effective_compilation?: Compilation
  eligibility_graph?: EligibilityGraph
  root_outcome?: Outcome
  policy_resolution?: PolicyResolution
  exception_overlay?: ExceptionOverlay
  semantic_fingerprint?: string
}

export type Assignment = { evidence_id: string; requirement_id: string }

export type ObjectiveVector = {
  root_status_rank: number
  progress_score: number
  completed_satisfied_nodes: number
  provisional_satisfied_nodes: number
  exception_restraint: number
  overlap_restraint: number
  scarcity_preservation: number
  assignment_efficiency: number
}

export type SolverTraceStep = {
  sequence: number
  code: string
  message: string
  evidence_id?: string
  requirement_id?: string
  details?: Record<string, unknown>
}

export type SolverBackend = 'auto' | 'greedy' | 'exhaustive' | 'matching' | 'cp_sat'

export type AllocationSolution = {
  backend: SolverBackend
  solve_status: string
  is_optimal: boolean
  assignments: Assignment[]
  root_outcome: Outcome
  objective: ObjectiveVector
  canonical_key: string[]
  trace: SolverTraceStep[]
  semantic_fingerprint: string
}

export type AllocationProblem = {
  semantic_fingerprint: string
  topology: string
  estimated_state_count: number
  overlap_rules?: Array<Record<string, unknown>>
  sharing_permissions?: Array<Record<string, unknown>>
  forced_assignments?: Assignment[]
  components: Array<{ component_id: string; requirement_ids: string[]; evidence_ids: string[]; edge_count: number }>
  leaf_demands: Array<{
    requirement_id: string
    demand: number
    scope_id?: string
    consumption_dimension?: string
    waived?: boolean
    candidate_evidence_ids: string[]
    unknown_evidence_ids: string[]
  }>
}

export type AllocationRun = {
  backend_requested: SolverBackend
  backend_selected: SolverBackend
  problem: AllocationProblem & { program: Program; eligibility_graph: EligibilityGraph }
  solution_set: {
    backend: SolverBackend
    solve_status: string
    primary?: AllocationSolution
    alternatives: AllocationSolution[]
    diagnostics: Diagnostic[]
    stats: Record<string, unknown>
    support: { supported: boolean; reasons: string[]; capability_region?: string }
  }
  validation?: { valid: boolean; diagnostics: Diagnostic[] }
  diagnostics: Diagnostic[]
  semantic_fingerprint: string
}

export type PolicyResolution = {
  active_layer_ids: string[]
  ignored_layer_ids: string[]
  field_sources: Record<string, string>
  effective_policy: Record<string, unknown>
  diagnostics: Diagnostic[]
  semantic_fingerprint: string
}

export type ExceptionOverlay = {
  waived_requirement_ids: string[]
  substitutions: Array<Record<string, unknown>>
  exclusions: Array<Record<string, unknown>>
  sharing_permissions: Array<Record<string, unknown>>
  forced_assignments: Array<Record<string, unknown>>
  facts: Array<{ exception_id: string; operation: string; status: string; message: string }>
  diagnostics: Diagnostic[]
  semantic_fingerprint: string
}

export type ProgramSolveResult = {
  status: string
  compilation: Compilation
  effective_compilation?: Compilation
  policy_resolution?: PolicyResolution
  exception_overlay?: ExceptionOverlay
  eligibility_graph?: EligibilityGraph
  run?: AllocationRun
  diagnostics: Diagnostic[]
  semantic_fingerprint?: string
}

export type Divergence = {
  code: string
  message: string
  backends: SolverBackend[]
  details?: Record<string, unknown>
}

export type ProgramSolverComparison = {
  compilation: Compilation
  effective_compilation?: Compilation
  policy_resolution?: PolicyResolution
  exception_overlay?: ExceptionOverlay
  eligibility_graph?: EligibilityGraph
  comparison?: {
    runs: AllocationRun[]
    divergences: Divergence[]
    consensus_status?: string
    semantic_fingerprint: string
  }
  diagnostics: Diagnostic[]
  semantic_fingerprint?: string
}

export type ContributionLedger = {
  consumptions: Array<{
    evidence_id: string
    requirement_id: string
    scope_id: string
    consumption_dimension: string
    kind: string
    exception_refs: string[]
  }>
  aggregates: Array<{
    requirement_id: string
    kind: string
    measurement: {
      completed_amount: number
      total_amount: number
      required_amount: number
      policy_refs: string[]
      contributions: Array<Record<string, unknown>>
      metadata: Record<string, unknown>
    }
  }>
  overlap_observations: Array<{
    rule_id: string
    shared_evidence_ids: string[]
    count: number
    limit?: number
    violated: boolean
    discouraged_penalty: number
  }>
  semantic_fingerprint: string
}

export type DecisionFact = {
  fact_id: string
  code: string
  category: string
  message: string
  subject_refs: string[]
  evidence_refs: string[]
  rule_refs: string[]
  exception_refs: string[]
  parent_fact_ids: string[]
  details: Record<string, unknown>
}

export type ExplanationGraph = {
  root_fact_ids: string[]
  facts: DecisionFact[]
  semantic_fingerprint: string
}

export type ExplanationProjection = {
  audience: string
  summary: string
  sections: Array<{ heading: string; messages: string[]; fact_ids: string[] }>
  source_graph_fingerprint: string
}

export type AuditCertificate = {
  certificate_id: string
  certificate_status: string
  audit_status: string
  temporal_context: Record<string, unknown>
  input_fingerprints: Record<string, string>
  program_id: string
  program_version: string
  catalog_id?: string
  solver_backend: string
  solver_status: string
  assignments: Assignment[]
  root_outcome: Outcome
  validation_passed: boolean
  semantic_fingerprint: string
}

export type AuditResult = {
  status: string
  context: Record<string, unknown>
  base_compilation: Compilation
  effective_compilation?: Compilation
  policy_resolution?: PolicyResolution
  exception_overlay?: ExceptionOverlay
  eligibility_graph?: EligibilityGraph
  allocation_run?: AllocationRun
  contribution_ledger?: ContributionLedger
  explanation_graph?: ExplanationGraph
  projections: ExplanationProjection[]
  certificate?: AuditCertificate
  diagnostics: Diagnostic[]
  semantic_fingerprint?: string
  trace_bundle?: TraceBundle
}

export type AuditReplayResult = {
  replay: AuditResult
  comparison?: {
    equivalent: boolean
    divergences: Array<{ code: string; message: string; left?: unknown; right?: unknown }>
  }
  reproduced: boolean
  diagnostics: Diagnostic[]
}

export type ScenarioFamily = 'REQ' | 'ELG' | 'ALC' | 'CON' | 'AGG' | 'EVD' | 'POL' | 'EXC' | 'VER' | 'UNK' | 'OBJ' | 'EXP'

export type KernelRequirement = {
  requirement_id: string
  demand: number
  distinct_by?: 'course' | 'attempt' | 'subject'
  scope_id?: string
  consumption_dimension?: string
  label?: string
}

export type KernelEvidence = {
  evidence_id: string
  course_id?: string
  subject?: string
  number?: string
  status?: string
  grade?: string
  units?: number
  label?: string
}

export type SemanticKernel = {
  schema_version: 'semantic-kernel.v1'
  kernel_id: string
  title: string
  requirements: KernelRequirement[]
  evidence: KernelEvidence[]
  eligibility: Array<{
    evidence_id: string
    requirement_id: string
    state: 'eligible' | 'unknown' | 'ineligible'
    reason?: string
  }>
  root_kind?: 'all_of' | 'any_of' | 'at_least'
  root_count?: number
}

export type ScenarioSpec = {
  schema_version: 'scenario.v1'
  scenario_id: string
  version: string
  title: string
  description?: string
  intent: {
    families: ScenarioFamily[]
    behaviors_under_test?: string[]
    bug_classes?: string[]
    semantic_claims?: string[]
  }
  construction: {
    mode: 'kernel' | 'explicit' | 'derived' | 'generated'
    kernel?: SemanticKernel
    world?: Record<string, unknown>
    parent_scenario_ids?: string[]
    transformations?: Array<Record<string, unknown>>
    seed?: number
  }
  query: { kind: 'audit' | 'solve' | 'compare_backends' }
  execution_profiles: Array<{
    profile_id: string
    backend: SolverBackend
    objective?: Record<string, unknown>
    limits?: Record<string, unknown>
  }>
  oracle: Record<string, unknown>
  expectations: Record<string, unknown>
  tags?: string[]
}

export type CoverageSignature = {
  families: ScenarioFamily[]
  requirement_primitives: string[]
  requirement_topologies: string[]
  evidence_families: string[]
  eligibility_motifs: string[]
  consumption_dimensions: string[]
  policy_families: string[]
  exception_operations: string[]
  objective_conditions: string[]
  temporal_conditions: string[]
  information_states: string[]
  expected_statuses: string[]
  solver_capabilities: string[]
  scale_bucket: string
}

export type ScenarioExecution = {
  scenario: ScenarioSpec
  materialized: {
    scenario_id: string
    world: Record<string, unknown>
    source_kernel?: SemanticKernel
    diagnostics: Diagnostic[]
    semantic_fingerprint: string
  }
  runs: AllocationRun[]
  oracle: {
    kinds: string[]
    passed: boolean
    findings: Array<{ code: string; passed: boolean; message: string; details?: Record<string, unknown> }>
    authoritative_run?: AllocationRun
    differential_divergences: Array<Record<string, unknown>>
  }
  coverage: CoverageSignature
  status: 'passed' | 'failed' | 'invalid' | 'unsupported'
  diagnostics: Diagnostic[]
  semantic_fingerprint: string
}

export type CoverageLedger = {
  observations: Array<Record<string, unknown>>
  family_counts: Record<string, number>
  motif_counts: Record<string, number>
  primitive_counts: Record<string, number>
  interaction_counts: Record<string, number>
  status_counts: Record<string, number>
  semantic_fingerprint: string
}

export type CoveragePlan = {
  gaps: Array<{
    axis: string
    value: string
    priority: number
    rationale: string
    suggested_generator?: Record<string, unknown>
  }>
  covered_families: string[]
  missing_families: string[]
  semantic_fingerprint: string
}

export type BoundedUniverseResult = {
  spec: Record<string, unknown>
  labeled_graph_count: number
  accepted_labeled_graph_count: number
  non_isomorphic_graph_count: number
  feasible_count: number
  infeasible_count: number
  motif_counts: Record<string, number>
  graphs: Array<{
    canonical_key: string
    edge_count: number
    motifs: string[]
    feasible: boolean
    optimal_status: string
    scenario?: ScenarioSpec
  }>
  semantic_fingerprint: string
}

export type ShrinkResult = {
  original: ScenarioSpec
  minimized: ScenarioSpec
  iterations: number
  removed_requirements: number
  removed_evidence: number
  removed_edges: number
  failure_preserved: boolean
  execution: ScenarioExecution
}

export type TraceStage = {
  stage: string
  invocation: number
  status: 'ok' | 'error' | 'cancelled'
  started_offset_ms: number
  duration_ms: number
  attributes: Record<string, unknown>
}

export type TraceBundle = {
  trace_id: string
  operation: string
  started_at: string
  ended_at: string
  duration_ms: number
  status: 'ok' | 'error' | 'cancelled'
  stages: TraceStage[]
  events: Array<Record<string, unknown>>
  attributes: Record<string, unknown>
  semantic_fingerprint: string
}

export type DistributionSummary = {
  count: number
  minimum_ms: number
  median_ms: number
  mean_ms: number
  p95_ms: number
  maximum_ms: number
  stdev_ms: number
}

export type BenchmarkReport = {
  report_id: string
  created_at: string
  suite_name: string
  environment: Record<string, string>
  cases: Array<{
    case_id: string
    title: string
    backend: string
    total: DistributionSummary
    stages: Record<string, DistributionSummary>
    last_trace: TraceBundle
    tags: string[]
  }>
  metadata: Record<string, unknown>
  semantic_fingerprint: string
}

export type CompatibilityManifest = {
  package_version: string
  schema_fingerprints: Record<string, string>
  public_schemas: string[]
  semantic_fingerprint: string
}

export type ExecutionJob = {
  job_id: string
  kind: string
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  created_at: string
  updated_at: string
  started_at?: string
  finished_at?: string
  cancel_requested: boolean
  progress: number
  message?: string
  trace_id?: string
  result_artifact_id?: string
  error_code?: string
  error_message?: string
  semantic_fingerprint: string
}

export type ExecutionArtifact = {
  artifact_id: string
  job_id: string
  kind: 'result' | 'trace' | 'error' | 'log'
  content_type: string
  payload: Record<string, unknown>
  created_at: string
  byte_size: number
  semantic_fingerprint: string
}
