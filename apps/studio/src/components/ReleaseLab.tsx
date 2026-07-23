import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import type {
  BenchmarkReport,
  CompatibilityManifest,
  ExecutionArtifact,
  ExecutionJob
} from '../types'

export function ReleaseLab({ onExit }: { onExit: () => void }) {
  const [benchmark, setBenchmark] = useState<BenchmarkReport>()
  const [manifest, setManifest] = useState<CompatibilityManifest>()
  const [jobs, setJobs] = useState<ExecutionJob[]>([])
  const [selectedJobId, setSelectedJobId] = useState<string>()
  const [artifacts, setArtifacts] = useState<ExecutionArtifact[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()

  const selected = jobs.find(job => job.job_id === selectedJobId)
  const stageRows = useMemo(() => {
    if (!benchmark?.cases.length) return []
    const names = new Set<string>()
    benchmark.cases.forEach(item => Object.keys(item.stages).forEach(name => names.add(name)))
    return [...names].sort().map(stage => ({
      stage,
      values: benchmark.cases.map(item => item.stages[stage]?.median_ms)
    }))
  }, [benchmark])

  async function run<T>(action: () => Promise<T>, accept: (value: T) => void) {
    setBusy(true)
    setError(undefined)
    try { accept(await action()) }
    catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)) }
    finally { setBusy(false) }
  }

  function refreshJobs(select?: string) {
    void run(api.listOperations, result => {
      setJobs(result.jobs)
      if (select) setSelectedJobId(select)
    })
  }

  function runBenchmark() {
    void run(
      () => api.runBenchmark({
        suite_name: 'studio-smoke',
        scenario_ids: ['REQ-001', 'ALC-002', 'AGG-001'],
        warmups: 0,
        iterations: 3
      }),
      setBenchmark
    )
  }

  function queueBenchmark() {
    const key = `studio-benchmark-${Date.now()}`
    void run(
      () => api.submitOperation('benchmark', {
        spec: {
          suite_name: 'studio-queued',
          scenario_ids: ['REQ-001', 'ALC-002', 'UNK-001'],
          warmups: 0,
          iterations: 3
        }
      }, key),
      job => refreshJobs(job.job_id)
    )
  }

  function loadArtifacts(jobId: string) {
    setSelectedJobId(jobId)
    void run(() => api.operationArtifacts(jobId), result => setArtifacts(result.artifacts))
  }

  function cancel(jobId: string) {
    void run(() => api.cancelOperation(jobId), () => refreshJobs(jobId))
  }

  useEffect(() => {
    void api.compatibilityManifest().then(setManifest).catch(cause => setError(String(cause)))
    void api.listOperations().then(result => setJobs(result.jobs)).catch(cause => setError(String(cause)))
  }, [])

  return <main className="app-shell release-lab-shell">
    <header className="topbar">
      <div>
        <h1>ReqGraph Release Lab</h1>
        <p>Performance, compatibility, durable operations, traces, and release readiness</p>
      </div>
      <div className="actions">
        <button onClick={onExit}>Audit Workbench</button>
        <button onClick={runBenchmark} disabled={busy}>Run benchmark</button>
        <button onClick={queueBenchmark} disabled={busy}>Queue benchmark</button>
        <button className="primary" onClick={() => refreshJobs()} disabled={busy}>Refresh operations</button>
      </div>
    </header>

    <section className="metrics">
      <div><span>Package</span><strong>{manifest?.package_version ?? '—'}</strong></div>
      <div><span>Public schemas</span><strong>{manifest?.public_schemas.length ?? '—'}</strong></div>
      <div><span>Benchmark cases</span><strong>{benchmark?.cases.length ?? '—'}</strong></div>
      <div><span>Operations</span><strong>{jobs.length}</strong></div>
      <div><span>Running</span><strong>{jobs.filter(job => job.status === 'running').length}</strong></div>
      <div><span>Failed</span><strong>{jobs.filter(job => job.status === 'failed').length}</strong></div>
    </section>

    {error && <div className="error-banner">{error}</div>}

    <section className="release-grid">
      <article>
        <div className="panel-heading"><h2>Benchmark suite</h2><span>{benchmark?.suite_name ?? 'Not run'}</span></div>
        {benchmark ? <>
          <table className="data-table">
            <thead><tr><th>Case</th><th>Median</th><th>P95</th><th>Backend</th></tr></thead>
            <tbody>{benchmark.cases.map(item => <tr key={item.case_id}>
              <td>{item.title}</td>
              <td>{item.total.median_ms.toFixed(2)} ms</td>
              <td>{item.total.p95_ms.toFixed(2)} ms</td>
              <td>{item.backend}</td>
            </tr>)}</tbody>
          </table>
          <h3>Stage medians</h3>
          <table className="data-table">
            <thead><tr><th>Stage</th>{benchmark.cases.map(item => <th key={item.case_id}>{item.case_id}</th>)}</tr></thead>
            <tbody>{stageRows.map(row => <tr key={row.stage}>
              <td>{row.stage}</td>
              {row.values.map((value, index) => <td key={`${row.stage}-${index}`}>{value === undefined ? '—' : `${value.toFixed(2)} ms`}</td>)}
            </tr>)}</tbody>
          </table>
        </> : <p className="empty-state">Run the deterministic scenario smoke suite to inspect full-pipeline and per-stage latency.</p>}
      </article>

      <article>
        <div className="panel-heading"><h2>Durable operations</h2><span>SQLite + bounded workers</span></div>
        <div className="operation-list">
          {jobs.map(job => <button
            key={job.job_id}
            className={`operation-row ${selectedJobId === job.job_id ? 'selected' : ''}`}
            onClick={() => loadArtifacts(job.job_id)}
          >
            <span><strong>{job.kind}</strong><small>{job.job_id.slice(0, 18)}</small></span>
            <span><strong className={`status ${job.status}`}>{job.status}</strong><small>{Math.round(job.progress * 100)}%</small></span>
          </button>)}
          {!jobs.length && <p className="empty-state">No persisted operations yet.</p>}
        </div>
        {selected && <div className="operation-detail">
          <h3>Selected operation</h3>
          <pre>{JSON.stringify(selected, null, 2)}</pre>
          {['queued', 'running'].includes(selected.status) && <button onClick={() => cancel(selected.job_id)}>Cancel operation</button>}
        </div>}
      </article>

      <article>
        <div className="panel-heading"><h2>Artifacts and traces</h2><span>{artifacts.length} loaded</span></div>
        {artifacts.map(artifact => <details key={artifact.artifact_id} className="artifact-row" open={artifact.kind === 'trace'}>
          <summary><strong>{artifact.kind}</strong><span>{artifact.byte_size.toLocaleString()} bytes</span></summary>
          <pre>{JSON.stringify(artifact.payload, null, 2)}</pre>
        </details>)}
        {!artifacts.length && <p className="empty-state">Select a completed operation to inspect its result, error, and trace artifacts.</p>}
      </article>

      <article>
        <div className="panel-heading"><h2>Compatibility manifest</h2><span>{manifest?.semantic_fingerprint.slice(0, 20) ?? '—'}</span></div>
        {manifest ? <>
          <p>Every public JSON Schema is fingerprinted for release-to-release compatibility checks.</p>
          <div className="schema-list">{manifest.public_schemas.map(name => <div key={name}>
            <span>{name}</span><code>{manifest.schema_fingerprints[name].slice(7, 19)}</code>
          </div>)}</div>
        </> : <p className="empty-state">Loading compatibility manifest…</p>}
      </article>
    </section>
  </main>
}
