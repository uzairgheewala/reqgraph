import { useMemo, useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import Editor from '@monaco-editor/react'
import { Background, Controls, MiniMap, ReactFlow } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import YAML from 'yaml'
import type { editor } from 'monaco-editor'
import { api } from './api'
import { CertificatePanel } from './components/CertificatePanel'
import { ContributionPanel } from './components/ContributionPanel'
import { Diagnostics } from './components/Diagnostics'
import { ExplanationPanel } from './components/ExplanationPanel'
import { OutcomeTree } from './components/OutcomeTree'
import { OverlayPanel } from './components/OverlayPanel'
import { SolverPanel } from './components/SolverPanel'
import { ScenarioLab } from './components/ScenarioLab'
import { ReleaseLab } from './components/ReleaseLab'
import {
  defaultContext,
  defaultEvidence,
  defaultExceptions,
  defaultPolicies,
  defaultProgram
} from './fixtures'
import { buildGraph } from './graph'
import type {
  AllocationRun,
  AuditReplayResult,
  AuditResult,
  Compilation,
  Evaluation,
  ProgramSolveResult,
  ProgramSolverComparison,
  SolverBackend
} from './types'

const tabs = ['program', 'evidence', 'policies', 'exceptions', 'context'] as const
type EditorTab = typeof tabs[number]
type BottomTab =
  | 'diagnostics'
  | 'outcome'
  | 'solvers'
  | 'contributions'
  | 'explanations'
  | 'certificate'
  | 'overlays'
  | 'comparison'
  | 'trace'
  | 'normalized'
  | 'eligibility'

const solverChoices: SolverBackend[] = ['auto', 'greedy', 'exhaustive', 'matching', 'cp_sat']

export default function App() {
  const [workspaceMode, setWorkspaceMode] = useState<'audit' | 'scenarios' | 'release'>('audit')
  const [program, setProgram] = useState(defaultProgram)
  const [evidence, setEvidence] = useState(defaultEvidence)
  const [policies, setPolicies] = useState(defaultPolicies)
  const [exceptions, setExceptions] = useState(defaultExceptions)
  const [context, setContext] = useState(defaultContext)
  const [editorTab, setEditorTab] = useState<EditorTab>('program')
  const [bottomTab, setBottomTab] = useState<BottomTab>('diagnostics')
  const [compilation, setCompilation] = useState<Compilation>()
  const [evaluation, setEvaluation] = useState<Evaluation>()
  const [solveResult, setSolveResult] = useState<ProgramSolveResult>()
  const [comparison, setComparison] = useState<ProgramSolverComparison>()
  const [auditResult, setAuditResult] = useState<AuditResult>()
  const [replayResult, setReplayResult] = useState<AuditReplayResult>()
  const [backend, setBackend] = useState<SolverBackend>('auto')
  const [selectedBackend, setSelectedBackend] = useState<SolverBackend>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [selectedNodeId, setSelectedNodeId] = useState<string>()
  const editorRef = useRef<editor.IStandaloneCodeEditor | null>(null)

  const runs = useMemo<AllocationRun[]>(() => {
    if (auditResult?.allocation_run) return [auditResult.allocation_run]
    if (comparison?.comparison?.runs) return comparison.comparison.runs
    if (solveResult?.run) return [solveResult.run]
    return []
  }, [auditResult, comparison, solveResult])

  const activeRun = useMemo(() => {
    if (!runs.length) return undefined
    return runs.find(run => run.backend_selected === selectedBackend && run.solution_set.primary)
      ?? runs.find(run => run.solution_set.primary)
      ?? runs[0]
  }, [runs, selectedBackend])

  const activeCompilation = auditResult?.effective_compilation
    ?? comparison?.effective_compilation
    ?? solveResult?.effective_compilation
    ?? evaluation?.effective_compilation
    ?? comparison?.compilation
    ?? solveResult?.compilation
    ?? evaluation?.compilation
    ?? compilation
  const activeEligibility = auditResult?.eligibility_graph
    ?? comparison?.eligibility_graph
    ?? solveResult?.eligibility_graph
    ?? evaluation?.eligibility_graph
  const activeAssignments = auditResult?.certificate?.assignments
    ?? activeRun?.solution_set.primary?.assignments
    ?? []
  const graph = useMemo(
    () => buildGraph(activeCompilation, activeEligibility, activeAssignments),
    [activeCompilation, activeEligibility, activeAssignments]
  )
  const selectedNode = graph.nodes.find(node => node.id === selectedNodeId)
  const selectedEligibility = activeEligibility?.edges.filter(
    edge => `req:${edge.requirement_id}` === selectedNodeId || `ev:${edge.evidence_id}` === selectedNodeId
  ) ?? []

  const editorValue = {
    program,
    evidence,
    policies,
    exceptions,
    context
  }[editorTab]

  function setEditorValue(value: string) {
    if (editorTab === 'program') setProgram(value)
    else if (editorTab === 'evidence') setEvidence(value)
    else if (editorTab === 'policies') setPolicies(value)
    else if (editorTab === 'exceptions') setExceptions(value)
    else setContext(value)
  }

  function parsedInputs() {
    return {
      evidence: YAML.parse(evidence),
      policies: YAML.parse(policies),
      exceptions: YAML.parse(exceptions),
      context: YAML.parse(context)
    }
  }

  function resetExecution() {
    setEvaluation(undefined)
    setSolveResult(undefined)
    setComparison(undefined)
    setAuditResult(undefined)
    setReplayResult(undefined)
    setSelectedBackend(undefined)
  }

  async function execute<T>(action: () => Promise<T>, accept: (result: T) => void) {
    setBusy(true)
    setError(undefined)
    try { accept(await action()) }
    catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  function compile() {
    void execute(() => api.compile(program), result => {
      setCompilation(result)
      resetExecution()
      setBottomTab('diagnostics')
    })
  }

  function evaluate() {
    const inputs = parsedInputs()
    void execute(
      () => api.evaluate(program, inputs.evidence, inputs.policies, inputs.exceptions, inputs.context),
      result => {
        setCompilation(result.compilation)
        setEvaluation(result)
        setSolveResult(undefined); setComparison(undefined); setAuditResult(undefined); setReplayResult(undefined)
        setSelectedBackend(undefined)
        setBottomTab('outcome')
      }
    )
  }

  function solve() {
    const inputs = parsedInputs()
    void execute(
      () => api.solve(program, inputs.evidence, inputs.policies, inputs.exceptions, inputs.context, backend),
      result => {
        setCompilation(result.compilation)
        setSolveResult(result)
        setEvaluation(undefined); setComparison(undefined); setAuditResult(undefined); setReplayResult(undefined)
        setSelectedBackend(result.run?.backend_selected)
        setBottomTab('solvers')
      }
    )
  }

  function compare() {
    const inputs = parsedInputs()
    void execute(
      () => api.compare(program, inputs.evidence, inputs.policies, inputs.exceptions, inputs.context),
      result => {
        setCompilation(result.compilation)
        setComparison(result)
        setEvaluation(undefined); setSolveResult(undefined); setAuditResult(undefined); setReplayResult(undefined)
        setSelectedBackend(result.comparison?.runs.find(run => run.solution_set.primary?.is_optimal)?.backend_selected)
        setBottomTab('solvers')
      }
    )
  }

  function audit() {
    const inputs = parsedInputs()
    void execute(
      () => api.audit(program, inputs.evidence, inputs.policies, inputs.exceptions, inputs.context, backend),
      result => {
        setCompilation(result.base_compilation)
        setAuditResult(result)
        setEvaluation(undefined); setSolveResult(undefined); setComparison(undefined); setReplayResult(undefined)
        setSelectedBackend(result.allocation_run?.backend_selected)
        setBottomTab('certificate')
      }
    )
  }

  function replay() {
    if (!auditResult?.certificate) return
    const inputs = parsedInputs()
    void execute(
      () => api.replay(auditResult.certificate, program, inputs.evidence, inputs.policies, inputs.exceptions, backend),
      result => {
        setReplayResult(result)
        setBottomTab('certificate')
      }
    )
  }

  const diagnostics = auditResult?.diagnostics
    ?? comparison?.diagnostics
    ?? solveResult?.diagnostics
    ?? evaluation?.diagnostics
    ?? compilation?.diagnostics
    ?? []
  const activeOutcome = auditResult?.certificate?.root_outcome
    ?? activeRun?.solution_set.primary?.root_outcome
    ?? evaluation?.root_outcome
  const activeStatus = activeOutcome?.status
    ?? auditResult?.status
    ?? solveResult?.status
    ?? evaluation?.status
    ?? 'not run'
  const validation = auditResult?.certificate?.validation_passed ?? activeRun?.validation?.valid
  const fingerprint = auditResult?.semantic_fingerprint
    ?? comparison?.semantic_fingerprint
    ?? solveResult?.semantic_fingerprint
    ?? evaluation?.semantic_fingerprint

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

  const policyResolution = auditResult?.policy_resolution ?? solveResult?.policy_resolution ?? comparison?.policy_resolution ?? evaluation?.policy_resolution
  const exceptionOverlay = auditResult?.exception_overlay ?? solveResult?.exception_overlay ?? comparison?.exception_overlay ?? evaluation?.exception_overlay

  if (workspaceMode === 'scenarios') return <ScenarioLab onExit={() => setWorkspaceMode('audit')} />
  if (workspaceMode === 'release') return <ReleaseLab onExit={() => setWorkspaceMode('audit')} />

  return <main className="app-shell">
    <header className="topbar">
      <div><h1>ReqGraph Studio</h1><p>Milestone E production-ready audit, scenario, and operations laboratory</p></div>
      <div className="actions solver-actions">
        <button onClick={() => setWorkspaceMode('scenarios')}>Scenario Lab</button>
        <button onClick={() => setWorkspaceMode('release')}>Release Lab</button>
        <button onClick={compile} disabled={busy}>Compile</button>
        <button onClick={evaluate} disabled={busy}>Direct</button>
        <label className="backend-select">Backend
          <select value={backend} onChange={(event: ChangeEvent<HTMLSelectElement>) => setBackend(event.target.value as SolverBackend)} disabled={busy}>
            {solverChoices.map(item => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <button onClick={solve} disabled={busy}>Solve</button>
        <button onClick={compare} disabled={busy}>Compare</button>
        <button className="primary" onClick={audit} disabled={busy}>{busy ? 'Running…' : 'Audit'}</button>
        <button onClick={replay} disabled={busy || !auditResult?.certificate}>Replay</button>
      </div>
    </header>

    <section className="metrics">
      <div><span>Compile</span><strong>{activeCompilation?.status ?? 'not run'}</strong></div>
      <div><span>Audit</span><strong>{activeStatus}</strong></div>
      <div><span>Backend</span><strong>{activeRun?.backend_selected ?? 'direct'}</strong></div>
      <div><span>Validation</span><strong>{validation === undefined ? '—' : validation ? 'valid' : 'failed'}</strong></div>
      <div><span>Certificate</span><strong>{auditResult?.certificate?.certificate_status ?? '—'}</strong></div>
      <div><span>Fingerprint</span><strong title={fingerprint}>{fingerprint?.slice(7, 17) ?? '—'}</strong></div>
    </section>

    {error && <div className="error-banner">{error}</div>}

    <section className="workspace">
      <div className="editor-pane">
        <nav className="tabs scroll-tabs">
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
          {selectedEligibility.length > 0 && <><h2>Eligibility relations</h2><pre>{JSON.stringify(selectedEligibility, null, 2)}</pre></>}
        </> : <p>Select a requirement or evidence node. Scope, consumption dimension, assignment, and exception effects remain visible in the graph.</p>}
        <h2>Effective context</h2>
        <pre>{JSON.stringify({
          temporal: auditResult?.context ?? activeEligibility?.temporal_context,
          catalog: activeCompilation?.normalized_program?.catalog_id,
          policyLayers: policyResolution?.active_layer_ids,
          waived: exceptionOverlay?.waived_requirement_ids
        }, null, 2)}</pre>
        <h2>Allocation problem</h2>
        <pre>{JSON.stringify(activeRun ? {
          topology: activeRun.problem.topology,
          estimated_state_count: activeRun.problem.estimated_state_count,
          overlap_rules: activeRun.problem.overlap_rules,
          sharing_permissions: activeRun.problem.sharing_permissions,
          forced_assignments: activeRun.problem.forced_assignments,
          components: activeRun.problem.components,
          leaf_demands: activeRun.problem.leaf_demands
        } : {}, null, 2)}</pre>
      </aside>
    </section>

    <section className="bottom-pane">
      <nav className="tabs scroll-tabs">
        {(['diagnostics', 'outcome', 'solvers', 'contributions', 'explanations', 'certificate', 'overlays', 'comparison', 'trace', 'normalized', 'eligibility'] as BottomTab[]).map(tab => <button key={tab} className={bottomTab === tab ? 'active' : ''} onClick={() => setBottomTab(tab)}>{tab}</button>)}
      </nav>
      <div className="bottom-content">
        {bottomTab === 'diagnostics' && <Diagnostics diagnostics={diagnostics} />}
        {bottomTab === 'outcome' && <OutcomeTree outcome={activeOutcome} />}
        {bottomTab === 'solvers' && <SolverPanel runs={runs} selected={activeRun?.backend_selected} onSelect={setSelectedBackend} />}
        {bottomTab === 'contributions' && <ContributionPanel ledger={auditResult?.contribution_ledger} />}
        {bottomTab === 'explanations' && <ExplanationPanel graph={auditResult?.explanation_graph} projections={auditResult?.projections} />}
        {bottomTab === 'certificate' && <CertificatePanel certificate={auditResult?.certificate} replay={replayResult} />}
        {bottomTab === 'overlays' && <OverlayPanel policy={policyResolution} exceptions={exceptionOverlay} />}
        {bottomTab === 'comparison' && <pre>{JSON.stringify(comparison?.comparison?.divergences ?? replayResult?.comparison?.divergences ?? [], null, 2)}</pre>}
        {bottomTab === 'trace' && <pre>{JSON.stringify(activeRun?.solution_set.primary?.trace ?? [], null, 2)}</pre>}
        {bottomTab === 'normalized' && <pre>{JSON.stringify(activeCompilation?.normalized_program ?? {}, null, 2)}</pre>}
        {bottomTab === 'eligibility' && <pre>{JSON.stringify(activeEligibility ?? {}, null, 2)}</pre>}
      </div>
    </section>
  </main>
}
