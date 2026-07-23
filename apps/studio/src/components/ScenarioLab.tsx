import { useEffect, useMemo, useState } from 'react'
import type { ChangeEvent } from 'react'
import Editor from '@monaco-editor/react'
import { Background, Controls, MiniMap, ReactFlow } from '@xyflow/react'
import type { Edge, Node } from '@xyflow/react'
import YAML from 'yaml'
import { api } from '../api'
import { defaultScenario } from '../fixtures'
import type {
  BoundedUniverseResult,
  CoverageLedger,
  CoveragePlan,
  ScenarioExecution,
  ScenarioSpec,
  ShrinkResult
} from '../types'

const motifs = ['random', 'alternating_path', 'hall_deficiency', 'symmetric', 'disconnected', 'fork', 'join'] as const

type Props = { onExit: () => void }

type ScenarioGraph = { nodes: Node[]; edges: Edge[] }

function buildScenarioGraph(scenario?: ScenarioSpec, execution?: ScenarioExecution): ScenarioGraph {
  const kernel = scenario?.construction.kernel
  if (!kernel) return { nodes: [], edges: [] }
  const selected = new Set(
    execution?.oracle.authoritative_run?.solution_set.primary?.assignments.map(
      assignment => `${assignment.evidence_id}->${assignment.requirement_id}`
    ) ?? []
  )
  const canonicalByRaw = new Map<string, string>()
  execution?.oracle.authoritative_run?.problem.eligibility_graph.evidence.forEach(item => {
    item.selected_attempt_ids?.forEach((raw: string) => canonicalByRaw.set(raw, item.canonical_id))
  })
  const nodes: Node[] = [
    ...kernel.evidence.map((item, index) => ({
      id: `e:${item.evidence_id}`,
      position: { x: 20, y: 30 + index * 105 },
      data: { label: item.label ?? item.evidence_id, semantic: item },
      className: 'scenario-evidence-node'
    })),
    ...kernel.requirements.map((item, index) => ({
      id: `r:${item.requirement_id}`,
      position: { x: 470, y: 30 + index * 105 },
      data: { label: `${item.label ?? item.requirement_id} · demand ${item.demand}`, semantic: item },
      className: 'scenario-requirement-node'
    }))
  ]
  const edges: Edge[] = kernel.eligibility.map((relation, index) => {
    const canonical = canonicalByRaw.get(relation.evidence_id) ?? relation.evidence_id
    const isSelected = selected.has(`${canonical}->${relation.requirement_id}`)
    return {
      id: `edge:${index}`,
      source: `e:${relation.evidence_id}`,
      target: `r:${relation.requirement_id}`,
      label: isSelected ? 'selected' : relation.state,
      animated: isSelected,
      className: `scenario-edge scenario-edge-${relation.state}${isSelected ? ' scenario-edge-selected' : ''}`,
      data: relation
    }
  })
  return { nodes, edges }
}

export function ScenarioLab({ onExit }: Props) {
  const [source, setSource] = useState(defaultScenario)
  const [scenario, setScenario] = useState<ScenarioSpec>(() => YAML.parse(defaultScenario))
  const [execution, setExecution] = useState<ScenarioExecution>()
  const [corpus, setCorpus] = useState<ScenarioSpec[]>([])
  const [corpusSelection, setCorpusSelection] = useState('ALC-002')
  const [motif, setMotif] = useState<typeof motifs[number]>('alternating_path')
  const [coverage, setCoverage] = useState<CoverageLedger>()
  const [plan, setPlan] = useState<CoveragePlan>()
  const [universe, setUniverse] = useState<BoundedUniverseResult>()
  const [shrink, setShrink] = useState<ShrinkResult>()
  const [selectedId, setSelectedId] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const graph = useMemo(() => buildScenarioGraph(scenario, execution), [scenario, execution])
  const selected = graph.nodes.find(item => item.id === selectedId)

  useEffect(() => {
    void api.scenarioCorpus().then(result => {
      setCorpus(result.scenarios)
      if (result.scenarios.length && !result.scenarios.some(item => item.scenario_id === corpusSelection)) {
        setCorpusSelection(result.scenarios[0].scenario_id)
      }
    }).catch(err => setError(String(err)))
  }, [])

  async function action<T>(operation: () => Promise<T>, accept: (value: T) => void) {
    setBusy(true); setError(undefined)
    try { accept(await operation()) }
    catch (err) { setError(err instanceof Error ? err.message : String(err)) }
    finally { setBusy(false) }
  }

  function parseSource(): ScenarioSpec {
    const parsed = YAML.parse(source) as ScenarioSpec
    setScenario(parsed)
    return parsed
  }

  function run() {
    const parsed = parseSource()
    void action(() => api.runScenario(parsed), value => { setExecution(value); setShrink(undefined) })
  }

  function generate() {
    void action(
      () => api.generateScenario({
        generator_id: 'studio-generator', requirement_count: motif === 'join' ? 1 : motif === 'disconnected' ? 4 : 2,
        evidence_count: motif === 'fork' ? 1 : motif === 'disconnected' ? 4 : 2,
        motif, seed: 17, edge_probability: 0.5
      }),
      value => {
        setScenario(value); setSource(YAML.stringify(value)); setExecution(undefined); setShrink(undefined)
      }
    )
  }

  function transform(kind: string, relation: string) {
    const parsed = parseSource()
    void action(
      () => api.transformScenario(parsed, { kind, relation, parameters: {} }),
      value => { setScenario(value); setSource(YAML.stringify(value)); setExecution(undefined) }
    )
  }

  function shrinkFailure() {
    const parsed = parseSource()
    void action(
      () => api.shrinkScenario(parsed),
      value => {
        setShrink(value); setScenario(value.minimized); setSource(YAML.stringify(value.minimized)); setExecution(value.execution)
      }
    )
  }

  function enumerate() {
    void action(
      () => api.enumerateUniverse({ requirement_count: 2, evidence_count: 2, materialize_scenarios: true }),
      setUniverse
    )
  }

  function analyzeCorpus() {
    void action(
      async () => {
        const [ledger, coveragePlan] = await Promise.all([api.coverageLedger(corpus), api.coveragePlan(corpus)])
        return { ledger, coveragePlan }
      },
      value => { setCoverage(value.ledger); setPlan(value.coveragePlan) }
    )
  }

  function loadCorpus() {
    const value = corpus.find(item => item.scenario_id === corpusSelection)
    if (!value) return
    setScenario(value); setSource(YAML.stringify(value)); setExecution(undefined); setShrink(undefined)
  }

  return <main className="app-shell scenario-lab-shell">
    <header className="topbar">
      <div><h1>ReqGraph Scenario Lab</h1><p>Milestone D semantic kernels, adversarial generation, differential oracles, shrinking, and coverage</p></div>
      <div className="actions scenario-actions">
        <button onClick={onExit}>Audit Studio</button>
        <button className="primary" onClick={run} disabled={busy}>{busy ? 'Working…' : 'Run scenario'}</button>
      </div>
    </header>

    <section className="metrics">
      <div><span>Scenario</span><strong>{scenario.scenario_id}</strong></div>
      <div><span>Execution</span><strong>{execution?.status ?? 'not run'}</strong></div>
      <div><span>Oracle</span><strong>{execution ? execution.oracle.passed ? 'passed' : 'failed' : '—'}</strong></div>
      <div><span>Families</span><strong>{execution?.coverage.families.join(', ') ?? scenario.intent.families.join(', ')}</strong></div>
      <div><span>Motifs</span><strong>{execution?.coverage.eligibility_motifs.join(', ') || '—'}</strong></div>
      <div><span>Scale</span><strong>{execution?.coverage.scale_bucket ?? '—'}</strong></div>
    </section>

    {error && <div className="error-banner">{error}</div>}

    <section className="scenario-controls card-like">
      <label>Corpus scenario
        <select value={corpusSelection} onChange={(event: ChangeEvent<HTMLSelectElement>) => setCorpusSelection(event.target.value)}>
          {corpus.map(item => <option key={item.scenario_id} value={item.scenario_id}>{item.scenario_id} — {item.title}</option>)}
        </select>
      </label>
      <button onClick={loadCorpus} disabled={!corpus.length}>Load</button>
      <label>Generator motif
        <select value={motif} onChange={(event: ChangeEvent<HTMLSelectElement>) => setMotif(event.target.value as typeof motif)}>
          {motifs.map(item => <option key={item} value={item}>{item}</option>)}
        </select>
      </label>
      <button onClick={generate}>Generate</button>
      <button onClick={() => transform('reorder', 'equivalent')}>Reorder</button>
      <button onClick={() => transform('add_irrelevant_evidence', 'equivalent')}>Add irrelevant evidence</button>
      <button onClick={shrinkFailure}>Shrink failure</button>
      <button onClick={enumerate}>Enumerate 2×2</button>
      <button onClick={analyzeCorpus} disabled={!corpus.length}>Analyze corpus</button>
    </section>

    <section className="scenario-workspace">
      <div className="scenario-editor">
        <Editor
          height="100%"
          language="yaml"
          theme="vs-dark"
          value={source}
          onChange={value => setSource(value ?? '')}
          options={{ minimap: { enabled: false }, fontSize: 13, automaticLayout: true, wordWrap: 'on' }}
        />
      </div>
      <div className="scenario-graph">
        {graph.nodes.length ? <ReactFlow
          nodes={graph.nodes}
          edges={graph.edges}
          fitView
          nodesDraggable={false}
          nodesConnectable={false}
          onNodeClick={(_, node) => setSelectedId(node.id)}
        ><Background /><MiniMap /><Controls /></ReactFlow> : <div className="empty-state centered">Kernel graph unavailable for explicit-world scenarios.</div>}
      </div>
      <aside className="scenario-inspector">
        <h2>Selection</h2>
        <pre>{JSON.stringify(selected?.data.semantic ?? {}, null, 2)}</pre>
        <h2>Oracle findings</h2>
        <div className="finding-list">
          {execution?.oracle.findings.map(item => <div key={`${item.code}-${item.message}`} className={item.passed ? 'finding-pass' : 'finding-fail'}>
            <strong>{item.passed ? '✓' : '✕'} {item.code}</strong><span>{item.message}</span>
          </div>) ?? <p>Run the scenario to evaluate its expectation and differential contracts.</p>}
        </div>
      </aside>
    </section>

    <section className="scenario-results-grid">
      <article><h2>Backend results</h2><pre>{JSON.stringify(execution?.runs.map(run => ({
        backend: run.backend_selected,
        status: run.solution_set.solve_status,
        root: run.solution_set.primary?.root_outcome.status,
        optimal: run.solution_set.primary?.is_optimal,
        objective: run.solution_set.primary?.objective,
        assignments: run.solution_set.primary?.assignments,
        valid: run.validation?.valid
      })) ?? [], null, 2)}</pre></article>
      <article><h2>Coverage signature</h2><pre>{JSON.stringify(execution?.coverage ?? {}, null, 2)}</pre></article>
      <article><h2>Coverage ledger</h2><pre>{JSON.stringify(coverage ? {
        family_counts: coverage.family_counts,
        motif_counts: coverage.motif_counts,
        interaction_counts: coverage.interaction_counts
      } : {}, null, 2)}</pre></article>
      <article><h2>Coverage plan</h2><pre>{JSON.stringify(plan?.gaps.slice(0, 20) ?? [], null, 2)}</pre></article>
      <article><h2>Bounded universe</h2><pre>{JSON.stringify(universe ? {
        labeled: universe.labeled_graph_count,
        accepted: universe.accepted_labeled_graph_count,
        non_isomorphic: universe.non_isomorphic_graph_count,
        feasible: universe.feasible_count,
        infeasible: universe.infeasible_count,
        motifs: universe.motif_counts,
        graphs: universe.graphs
      } : {}, null, 2)}</pre></article>
      <article><h2>Shrink result</h2><pre>{JSON.stringify(shrink ? {
        iterations: shrink.iterations,
        failure_preserved: shrink.failure_preserved,
        removed_requirements: shrink.removed_requirements,
        removed_evidence: shrink.removed_evidence,
        removed_edges: shrink.removed_edges
      } : {}, null, 2)}</pre></article>
    </section>
  </main>
}
