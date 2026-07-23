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
  count?: number
  credits?: number
  distinct_by?: 'course' | 'attempt'
  children?: RequirementNode[]
  selector?: RequirementNode
}

export type Program = {
  program_id: string
  version: string
  title: string
  root: RequirementNode
  courses?: Array<{ course_id: string; title?: string; units?: number; tags?: string[] }>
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
}

export type EligibilityEdge = {
  evidence_id: string
  requirement_id: string
  state: 'eligible' | 'ineligible' | 'unknown'
  facts: Array<{ predicate: string; state: string; message: string; actual?: unknown; expected?: unknown }>
}

export type EligibilityGraph = {
  evidence: CanonicalEvidence[]
  requirement_ids: string[]
  edges: EligibilityEdge[]
}

export type Outcome = {
  requirement_id: string
  status: string
  satisfied_amount?: number
  required_amount?: number
  contributing_evidence?: string[]
  facts?: Array<{ code: string; message: string; entity_refs?: string[] }>
  child_outcomes?: Outcome[]
}

export type Evaluation = {
  status: string
  diagnostics: Diagnostic[]
  compilation: Compilation
  eligibility_graph?: EligibilityGraph
  root_outcome?: Outcome
  semantic_fingerprint?: string
}

export type Assignment = {
  evidence_id: string
  requirement_id: string
}

export type ObjectiveVector = {
  root_status_rank: number
  progress_score: number
  completed_satisfied_nodes: number
  provisional_satisfied_nodes: number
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

export type SolverBackend = 'auto' | 'greedy' | 'exhaustive' | 'matching' | 'cp_sat'

export type AllocationProblem = {
  semantic_fingerprint: string
  topology: string
  estimated_state_count: number
  components: Array<{ component_id: string; requirement_ids: string[]; evidence_ids: string[]; edge_count: number }>
  leaf_demands: Array<{ requirement_id: string; demand: number; candidate_evidence_ids: string[]; unknown_evidence_ids: string[] }>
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

export type ProgramSolveResult = {
  status: string
  compilation: Compilation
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
