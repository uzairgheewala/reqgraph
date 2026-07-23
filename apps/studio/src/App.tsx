import { useMemo, useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import Editor from '@monaco-editor/react'
import { Background, Controls, MiniMap, ReactFlow } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import YAML from 'yaml'
import type { editor } from 'monaco-editor'
import { api } from './api'
import { Diagnostics } from './components/Diagnostics'
import { OutcomeTree } from './components/OutcomeTree'
import { SolverPanel } from './components/SolverPanel'
import { defaultEvidence, defaultPolicies, defaultProgram } from './fixtures'
import { buildGraph } from './graph'
import type {
  AllocationRun,
  Compilation,
  Evaluation,
  ProgramSolveResult,
  ProgramSolverComparison,
  SolverBackend
} from './types'

const tabs = ['program', 'evidence', 'policies'] as const
type EditorTab = typeof tabs[number]
type BottomTab = 'diagnostics' | 'outcome' | 'solvers' | 'comparison' | 'trace' | 'normalized' | 'eligibility'

const solverChoices: SolverBackend[] = ['auto', 'greedy', 'exhaustive', 'matching', 'cp_sat']

export default function App() {
  const [program, setProgram] = useState(defaultProgram)
  const [evidence, setEvidence] = useState(defaultEvidence)
  const [policies, setPolicies] = useState(defaultPolicies)
  const [editorTab, setEditorTab] = useState<EditorTab>('program')
  const [bottomTab, setBottomTab] = useState<BottomTab>('diagnostics')
  const [compilation, setCompilation] = useState<Compilation>()
  const [evaluation, setEvaluation] = useState<Evaluation>()
  const [solveResult, setSolveResult] = useState<ProgramSolveResult>()
  const [comparison, setComparison] = useState<ProgramSolverComparison>()
  const [backend, setBackend] = useState<SolverBackend>('auto')
  const [selectedBackend, setSelectedBackend] = useState<SolverBackend>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [selectedNodeId, setSelectedNodeId] = useState<string>()
  const editorRef = useRef<editor.IStandaloneCodeEditor | null>(null)

  const runs = useMemo<AllocationRun[]>(() => {
    if (comparison?.comparison?.runs) return comparison.comparison.runs
    if (solveResult?.run) return [solveResult.run]
    return []
  }, [comparison, solveResult])

  const activeRun = useMemo(() => {
    if (!runs.length) return undefined
    return runs.find(run => run.backend_selected === selectedBackend && run.solution_set.primary)
      ?? runs.find(run => run.solution_set.primary)
      ?? runs[0]
  }, [runs, selectedBackend])

  const activeCompilation = comparison?.compilation ?? solveResult?.compilation ?? evaluation?.compilation ?? compilation
  const activeEligibility = comparison?.eligibility_graph ?? solveResult?.eligibility_graph ?? evaluation?.eligibility_graph
  const activeAssignments = activeRun?.solution_set.primary?.assignments ?? []
  const graph = useMemo(
    () => buildGraph(activeCompilation, activeEligibility, activeAssignments),
    [activeCompilation, activeEligibility, activeAssignments]
  )
  const selectedNode = graph.nodes.find(node => node.id === selectedNodeId)
  const selectedEligibility = activeEligibility?.edges.filter(
    edge => `req:${edge.requirement_id}` === selectedNodeId || `ev:${edge.evidence_id}` === selectedNodeId
  ) ?? []

  const editorValue = editorTab === 'program' ? program : editorTab === 'evidence' ? evidence : policies
  const setEditorValue = (value: string) => editorTab === 'program' ? setProgram(value) : editorTab === 'evidence' ? setEvidence(value) : setPolicies(value)

  function parsedInputs() {
    return { evidence: YAML.parse(evidence), policies: YAML.parse(policies) }
  }

  function resetExecution() {
    setEvaluation(undefined)
    setSolveResult(undefined)
    setComparison(undefined)
    setSelectedBackend(undefined)
  }

  async function compile() {
    setBusy(true); setError(undefined)
    try {
      const result = await api.compile(program)
      setCompilation(result)
      resetExecution()
      setBottomTab('diagnostics')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  async function evaluate() {
    setBusy(true); setError(undefined)
    try {
      const inputs = parsedInputs()
      const result = await api.evaluate(program, inputs.evidence, inputs.policies)
      setCompilation(result.compilation)
      setEvaluation(result)
      setSolveResult(undefined)
      setComparison(undefined)
      setSelectedBackend(undefined)
      setBottomTab('outcome')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  async function solve() {
    setBusy(true); setError(undefined)
    try {
      const inputs = parsedInputs()
      const result = await api.solve(program, inputs.evidence, inputs.policies, backend)
      setCompilation(result.compilation)
      setSolveResult(result)
      setEvaluation(undefined)
      setComparison(undefined)
      setSelectedBackend(result.run?.backend_selected)
      setBottomTab('solvers')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  async function compare() {
    setBusy(true); setError(undefined)
    try {
      const inputs = parsedInputs()
      const result = await api.compare(program, inputs.evidence, inputs.policies)
      setCompilation(result.compilation)
      setComparison(result)
      setEvaluation(undefined)
      setSolveResult(undefined)
      setSelectedBackend(result.comparison?.runs.find(run => run.solution_set.primary?.is_optimal)?.backend_selected)
      setBottomTab('solvers')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  const diagnostics = comparison?.diagnostics ?? solveResult?.diagnostics ?? evaluation?.diagnostics ?? compilation?.diagnostics ?? []
  const activeOutcome = activeRun?.solution_set.primary?.root_outcome ?? evaluation?.root_outcome
  const activeStatus = activeOutcome?.status ?? solveResult?.status ?? evaluation?.status ?? 'not run'
  const validation = activeRun?.validation?.valid
  const fingerprint = comparison?.semantic_fingerprint ?? solveResult?.semantic_fingerprint ?? evaluation?.semantic_fingerprint

  function focusRequirementSource(flowId: string) {
    setSelectedNodeId(flowId)
    if (!flowId.startsWith('req:')) return
    const nodeId = flowId.slice(4)
    const lines = program.split('\n')
    const lineIndex = lines.findIndex(line => line.includes(`node_id: ${nodeId}`))
    if (lineIndex < 0) return
    setEditorTab('program')
    window.setTimeout(() => {
      editorRef.current?.revealLineInCenter(lineIndex + 1)
      editorRef.current?.setPosition({ lineNumber: lineIndex + 1, column: Math.max(1, lines[lineIndex].indexOf(nodeId) + 1) })
      editorRef.current?.focus()
    }, 0)
  }

  return <main className="app-shell">
    <header className="topbar">
      <div><h1>ReqGraph Studio</h1><p>Milestone B allocation and solver laboratory</p></div>
      <div className="actions solver-actions">
        <button onClick={compile} disabled={busy}>Compile</button>
        <button onClick={evaluate} disabled={busy}>Direct</button>
        <label className="backend-select">Backend
          <select value={backend} onChange={(event: ChangeEvent<HTMLSelectElement>) => setBackend(event.target.value as SolverBackend)} disabled={busy}>
            {solverChoices.map(item => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <button className="primary" onClick={solve} disabled={busy}>{busy ? 'Running…' : 'Solve'}</button>
        <button onClick={compare} disabled={busy}>Compare</button>
      </div>
    </header>

    <section className="metrics">
      <div><span>Compile</span><strong>{activeCompilation?.status ?? 'not run'}</strong></div>
      <div><span>Audit</span><strong>{activeStatus}</strong></div>
      <div><span>Backend</span><strong>{activeRun?.backend_selected ?? 'direct'}</strong></div>
      <div><span>Validation</span><strong>{validation === undefined ? '—' : validation ? 'valid' : 'failed'}</strong></div>
      <div><span>Fingerprint</span><strong title={fingerprint}>{fingerprint?.slice(7, 17) ?? '—'}</strong></div>
    </section>

    {error && <div className="error-banner">{error}</div>}

    <section className="workspace">
      <div className="editor-pane">
        <nav className="tabs">
          {tabs.map(tab => <button key={tab} className={editorTab === tab ? 'active' : ''} onClick={() => setEditorTab(tab)}>{tab}</button>)}
        </nav>
        <Editor
          height="100%"
          language="yaml"
          theme="vs-dark"
          value={editorValue}
          onChange={(value: string | undefined) => setEditorValue(value ?? '')}
          onMount={(instance: editor.IStandaloneCodeEditor) => { editorRef.current = instance }}
          options={{ minimap: { enabled: false }, fontSize: 13, automaticLayout: true, wordWrap: 'on' }}
        />
      </div>

      <div className="graph-pane">
        {graph.nodes.length ? <ReactFlow nodes={graph.nodes} edges={graph.edges} fitView nodesDraggable={false} nodesConnectable={false} onNodeClick={(_: unknown, node: { id: string }) => focusRequirementSource(node.id)}>
          <Background /><MiniMap pannable zoomable /><Controls />
        </ReactFlow> : <div className="empty-state centered">Compile or execute to visualize the semantic graph.</div>}
      </div>

      <aside className="inspector-pane">
        <h2>Selected entity</h2>
        {selectedNode ? <>
          <pre>{JSON.stringify(selectedNode.data.semantic ?? selectedNode.data, null, 2)}</pre>
          {selectedEligibility.length > 0 && <>
            <h2>Eligibility relations</h2>
            <pre>{JSON.stringify(selectedEligibility, null, 2)}</pre>
          </>}
        </> : <p>Select a requirement or evidence node. Assigned edges are rendered above ordinary eligibility edges.</p>}
        <h2>Allocation problem</h2>
        <pre>{JSON.stringify(activeRun ? {
          topology: activeRun.problem.topology,
          estimated_state_count: activeRun.problem.estimated_state_count,
          components: activeRun.problem.components,
          leaf_demands: activeRun.problem.leaf_demands
        } : {}, null, 2)}</pre>
        <h2>Run contract</h2>
        <p>Greedy is an intentionally non-authoritative baseline. Exact and specialized backends are validated independently before their result is accepted.</p>
      </aside>
    </section>

    <section className="bottom-pane">
      <nav className="tabs scroll-tabs">
        {(['diagnostics', 'outcome', 'solvers', 'comparison', 'trace', 'normalized', 'eligibility'] as BottomTab[]).map(tab => <button key={tab} className={bottomTab === tab ? 'active' : ''} onClick={() => setBottomTab(tab)}>{tab}</button>)}
      </nav>
      <div className="bottom-content">
        {bottomTab === 'diagnostics' && <Diagnostics diagnostics={diagnostics} />}
        {bottomTab === 'outcome' && <OutcomeTree outcome={activeOutcome} />}
        {bottomTab === 'solvers' && <SolverPanel runs={runs} selected={activeRun?.backend_selected} onSelect={setSelectedBackend} />}
        {bottomTab === 'comparison' && <pre>{JSON.stringify(comparison?.comparison?.divergences ?? [], null, 2)}</pre>}
        {bottomTab === 'trace' && <pre>{JSON.stringify(activeRun?.solution_set.primary?.trace ?? [], null, 2)}</pre>}
        {bottomTab === 'normalized' && <pre>{JSON.stringify(activeCompilation?.normalized_program ?? {}, null, 2)}</pre>}
        {bottomTab === 'eligibility' && <pre>{JSON.stringify(activeEligibility ?? {}, null, 2)}</pre>}
      </div>
    </section>
  </main>
}
