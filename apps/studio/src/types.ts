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

export type EligibilityEdge = {
  evidence_id: string
  requirement_id: string
  state: 'eligible' | 'ineligible' | 'unknown'
  facts: Array<{ predicate: string; state: string; message: string; actual?: unknown; expected?: unknown }>
}

export type Evaluation = {
  status: string
  diagnostics: Diagnostic[]
  compilation: Compilation
  eligibility_graph?: {
    evidence: Array<{ canonical_id: string; course_id: string; status: string; grade?: string; units_earned?: number }>
    requirement_ids: string[]
    edges: EligibilityEdge[]
  }
  root_outcome?: Outcome
  semantic_fingerprint?: string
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
