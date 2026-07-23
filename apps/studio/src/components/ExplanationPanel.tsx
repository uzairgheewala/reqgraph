import { useMemo, useState } from 'react'
import type { ExplanationGraph, ExplanationProjection } from '../types'

export function ExplanationPanel({ graph, projections }: {
  graph?: ExplanationGraph
  projections?: ExplanationProjection[]
}) {
  const [category, setCategory] = useState('all')
  const categories = useMemo(() => Array.from(new Set(graph?.facts.map(item => item.category) ?? [])).sort(), [graph])
  if (!graph) return <div className="empty-state">Run an audit to inspect native decision facts and audience projections.</div>
  const facts = category === 'all' ? graph.facts : graph.facts.filter(item => item.category === category)
  return <div className="explanation-layout">
    <section>
      <div className="panel-heading"><h3>Decision facts</h3><label>Category
        <select value={category} onChange={(event: { target: { value: string } }) => setCategory(event.target.value)}>
          <option value="all">all</option>{categories.map(item => <option key={item}>{item}</option>)}
        </select>
      </label></div>
      <div className="fact-list">{facts.map(item => <article className={`decision-fact category-${item.category}`} key={item.fact_id}>
        <header><code>{item.code}</code><span>{item.category}</span></header>
        <p>{item.message}</p>
        {(item.rule_refs.length > 0 || item.exception_refs.length > 0) && <small>
          {item.rule_refs.length > 0 && <>Rules: {item.rule_refs.join(', ')} </>}
          {item.exception_refs.length > 0 && <>Exceptions: {item.exception_refs.join(', ')}</>}
        </small>}
      </article>)}</div>
    </section>
    <section>
      <h3>Audience projections</h3>
      <div className="projection-list">{projections?.map(item => <article className="projection-card" key={item.audience}>
        <header><strong>{item.audience}</strong></header><p>{item.summary}</p>
        {item.sections.map(section => <details key={section.heading}><summary>{section.heading} ({section.messages.length})</summary>
          <ul>{section.messages.map((message, index) => <li key={`${section.heading}:${index}`}>{message}</li>)}</ul>
        </details>)}
      </article>)}</div>
    </section>
  </div>
}
