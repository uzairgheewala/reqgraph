import { useMemo, useRef, useState } from 'react'
import Editor from '@monaco-editor/react'
import { Background, Controls, MiniMap, ReactFlow } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import YAML from 'yaml'
import { api } from './api'
import { Diagnostics } from './components/Diagnostics'
import { OutcomeTree } from './components/OutcomeTree'
import { defaultEvidence, defaultPolicies, defaultProgram } from './fixtures'
import { buildGraph } from './graph'
import type { Compilation, Evaluation } from './types'
import type { editor } from 'monaco-editor'

const tabs = ['program', 'evidence', 'policies'] as const
type EditorTab = typeof tabs[number]
type BottomTab = 'diagnostics' | 'outcome' | 'normalized' | 'eligibility'

export default function App() {
  const [program, setProgram] = useState(defaultProgram)
  const [evidence, setEvidence] = useState(defaultEvidence)
  const [policies, setPolicies] = useState(defaultPolicies)
  const [editorTab, setEditorTab] = useState<EditorTab>('program')
  const [bottomTab, setBottomTab] = useState<BottomTab>('diagnostics')
  const [compilation, setCompilation] = useState<Compilation>()
  const [evaluation, setEvaluation] = useState<Evaluation>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [selectedNodeId, setSelectedNodeId] = useState<string>()
  const editorRef = useRef<editor.IStandaloneCodeEditor | null>(null)
  const graph = useMemo(() => buildGraph(evaluation ?? (compilation ? { compilation } as Evaluation : undefined)), [compilation, evaluation])
  const selectedNode = graph.nodes.find(node => node.id === selectedNodeId)
  const selectedEligibility = evaluation?.eligibility_graph?.edges.filter(edge => `req:${edge.requirement_id}` === selectedNodeId || `ev:${edge.evidence_id}` === selectedNodeId) ?? []

  const editorValue = editorTab === 'program' ? program : editorTab === 'evidence' ? evidence : policies
  const setEditorValue = (value: string) => editorTab === 'program' ? setProgram(value) : editorTab === 'evidence' ? setEvidence(value) : setPolicies(value)

  async function compile() {
    setBusy(true); setError(undefined)
    try {
      const result = await api.compile(program)
      setCompilation(result)
      setEvaluation(undefined)
      setBottomTab('diagnostics')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  async function evaluate() {
    setBusy(true); setError(undefined)
    try {
      const result = await api.evaluate(program, YAML.parse(evidence), YAML.parse(policies))
      setCompilation(result.compilation)
      setEvaluation(result)
      setBottomTab('outcome')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  const diagnostics = evaluation?.diagnostics ?? compilation?.diagnostics ?? []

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
      <div><h1>ReqGraph Studio</h1><p>Milestone A semantic workbench</p></div>
      <div className="actions">
        <button onClick={compile} disabled={busy}>Compile</button>
        <button className="primary" onClick={evaluate} disabled={busy}>{busy ? 'Running…' : 'Evaluate'}</button>
      </div>
    </header>

    <section className="metrics">
      <div><span>Compile</span><strong>{compilation?.status ?? 'not run'}</strong></div>
      <div><span>Audit</span><strong>{evaluation?.status ?? 'not run'}</strong></div>
      <div><span>Diagnostics</span><strong>{diagnostics.length}</strong></div>
      <div><span>Fingerprint</span><strong title={evaluation?.semantic_fingerprint}>{evaluation?.semantic_fingerprint?.slice(7, 17) ?? '—'}</strong></div>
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
          onChange={value => setEditorValue(value ?? '')}
          onMount={instance => { editorRef.current = instance }}
          options={{ minimap: { enabled: false }, fontSize: 13, automaticLayout: true, wordWrap: 'on' }}
        />
      </div>

      <div className="graph-pane">
        {graph.nodes.length ? <ReactFlow nodes={graph.nodes} edges={graph.edges} fitView nodesDraggable={false} nodesConnectable={false} onNodeClick={(_, node) => focusRequirementSource(node.id)}>
          <Background /><MiniMap pannable zoomable /><Controls />
        </ReactFlow> : <div className="empty-state centered">Compile or evaluate to visualize the semantic graph.</div>}
      </div>

      <aside className="inspector-pane">
        <h2>Selected entity</h2>
        {selectedNode ? <>
          <pre>{JSON.stringify(selectedNode.data, null, 2)}</pre>
          {selectedEligibility.length > 0 && <>
            <h2>Eligibility relations</h2>
            <pre>{JSON.stringify(selectedEligibility, null, 2)}</pre>
          </>}
        </> : <p>Select a requirement or evidence node. Requirement selections also reveal the nearest YAML declaration.</p>}
        <h2>Capabilities</h2>
        <pre>{JSON.stringify(compilation?.capabilities ?? {}, null, 2)}</pre>
        <h2>Run contract</h2>
        <p>Direct evaluation is authoritative only for uncontested cases. Contested evidence returns <code>ALLOCATION_REQUIRED</code>.</p>
      </aside>
    </section>

    <section className="bottom-pane">
      <nav className="tabs">
        {(['diagnostics', 'outcome', 'normalized', 'eligibility'] as BottomTab[]).map(tab => <button key={tab} className={bottomTab === tab ? 'active' : ''} onClick={() => setBottomTab(tab)}>{tab}</button>)}
      </nav>
      <div className="bottom-content">
        {bottomTab === 'diagnostics' && <Diagnostics diagnostics={diagnostics} />}
        {bottomTab === 'outcome' && <OutcomeTree outcome={evaluation?.root_outcome} />}
        {bottomTab === 'normalized' && <pre>{JSON.stringify(compilation?.normalized_program ?? {}, null, 2)}</pre>}
        {bottomTab === 'eligibility' && <pre>{JSON.stringify(evaluation?.eligibility_graph ?? {}, null, 2)}</pre>}
      </div>
    </section>
  </main>
}
