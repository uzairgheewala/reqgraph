import type { AllocationRun, SolverBackend } from '../types'

function objectiveTuple(run: AllocationRun) {
  const value = run.solution_set.primary?.objective
  if (!value) return '—'
  return [
    value.root_status_rank,
    value.progress_score,
    value.completed_satisfied_nodes,
    value.provisional_satisfied_nodes,
    value.exception_restraint,
    value.overlap_restraint,
    value.scarcity_preservation,
    value.assignment_efficiency
  ].join(' · ')
}

export function SolverPanel({ runs, selected, onSelect }: {
  runs: AllocationRun[]
  selected?: SolverBackend
  onSelect: (backend: SolverBackend) => void
}) {
  if (!runs.length) return <div className="empty-state">Run or compare solvers to inspect allocation behavior.</div>
  return <div className="solver-grid">
    {runs.map(run => {
      const solution = run.solution_set.primary
      return <button
        type="button"
        key={`${run.backend_requested}-${run.semantic_fingerprint}`}
        className={`solver-card ${selected === run.backend_selected ? 'selected' : ''}`}
        onClick={() => onSelect(run.backend_selected)}
      >
        <header>
          <strong>{run.backend_selected}</strong>
          <span className={`status ${solution?.root_outcome.status ?? 'indeterminate'}`}>
            {solution?.root_outcome.status ?? run.solution_set.solve_status}
          </span>
        </header>
        <dl>
          <div><dt>Solve</dt><dd>{run.solution_set.solve_status}</dd></div>
          <div><dt>Optimal</dt><dd>{solution?.is_optimal ? 'yes' : 'no'}</dd></div>
          <div><dt>Valid</dt><dd>{run.validation?.valid === undefined ? '—' : run.validation.valid ? 'yes' : 'no'}</dd></div>
          <div><dt>Assignments</dt><dd>{solution?.assignments.length ?? 0}</dd></div>
        </dl>
        <p className="objective-line" title="root · progress · completed · provisional · exception · overlap · scarcity · efficiency">
          {objectiveTuple(run)}
        </p>
      </button>
    })}
  </div>
}
