import type { Outcome } from '../types'

export function OutcomeTree({ outcome, depth = 0 }: { outcome?: Outcome; depth?: number }) {
  if (!outcome) return <div className="empty-state">Run an evaluation to inspect outcomes.</div>
  return <div className="outcome" style={{ marginLeft: depth * 12 }}>
    <div className="outcome-head">
      <span className={`status ${outcome.status}`}>{outcome.status}</span>
      <strong>{outcome.requirement_id}</strong>
      {outcome.required_amount !== undefined && <span>{outcome.satisfied_amount ?? 0}/{outcome.required_amount}</span>}
    </div>
    {outcome.facts?.map((fact, index) => <p key={index} className="fact"><code>{fact.code}</code> {fact.message}</p>)}
    {outcome.child_outcomes?.map(child => <OutcomeTree key={child.requirement_id} outcome={child} depth={depth + 1} />)}
  </div>
}
