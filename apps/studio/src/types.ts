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
