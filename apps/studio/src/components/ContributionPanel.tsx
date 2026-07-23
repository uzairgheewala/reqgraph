import type { ContributionLedger } from '../types'

export function ContributionPanel({ ledger }: { ledger?: ContributionLedger }) {
  if (!ledger) return <div className="empty-state">Run a certified audit to inspect multidimensional consumption.</div>
  return <div className="ledger-grid">
    <section>
      <h3>Exclusive consumption</h3>
      {ledger.consumptions.length ? <table className="data-table">
        <thead><tr><th>Evidence</th><th>Requirement</th><th>Scope</th><th>Dimension</th></tr></thead>
        <tbody>{ledger.consumptions.map(item => <tr key={`${item.evidence_id}:${item.requirement_id}`}>
          <td>{item.evidence_id}</td><td>{item.requirement_id}</td><td>{item.scope_id}</td><td>{item.consumption_dimension}</td>
        </tr>)}</tbody>
      </table> : <p className="empty-state">No exclusive assignments.</p>}
    </section>
    <section>
      <h3>Aggregate measurements</h3>
      <div className="aggregate-list">{ledger.aggregates.map(item => <article className="aggregate-card" key={item.requirement_id}>
        <header><strong>{item.requirement_id}</strong><span>{item.kind}</span></header>
        <p><b>{item.measurement.total_amount}</b> recognized · <b>{item.measurement.completed_amount}</b> completed · <b>{item.measurement.required_amount}</b> required</p>
        {item.measurement.policy_refs.length > 0 && <small>Policies: {item.measurement.policy_refs.join(', ')}</small>}
      </article>)}</div>
    </section>
    <section>
      <h3>Overlap observations</h3>
      {ledger.overlap_observations.length ? ledger.overlap_observations.map(item => <article className={`overlap-row ${item.violated ? 'violated' : ''}`} key={item.rule_id}>
        <strong>{item.rule_id}</strong><span>{item.count} shared / {item.limit ?? 'unbounded'} allowed</span>
        <small>{item.shared_evidence_ids.join(', ') || 'No shared evidence'}</small>
      </article>) : <p className="empty-state">No overlap rules applied.</p>}
    </section>
  </div>
}
