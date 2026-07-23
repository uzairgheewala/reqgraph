import type { AuditCertificate, AuditReplayResult } from '../types'

export function CertificatePanel({ certificate, replay }: {
  certificate?: AuditCertificate
  replay?: AuditReplayResult
}) {
  if (!certificate) return <div className="empty-state">Run an audit to produce a durable certificate.</div>
  return <div className="certificate-layout">
    <section className="certificate-summary">
      <header><div><span>Certificate</span><strong>{certificate.certificate_id}</strong></div><b className={`status ${certificate.audit_status}`}>{certificate.certificate_status}</b></header>
      <dl>
        <div><dt>Audit</dt><dd>{certificate.audit_status}</dd></div>
        <div><dt>Program</dt><dd>{certificate.program_id} @ {certificate.program_version}</dd></div>
        <div><dt>Catalog</dt><dd>{certificate.catalog_id ?? '—'}</dd></div>
        <div><dt>Solver</dt><dd>{certificate.solver_backend} · {certificate.solver_status}</dd></div>
        <div><dt>Validated</dt><dd>{certificate.validation_passed ? 'yes' : 'no'}</dd></div>
        <div><dt>Assignments</dt><dd>{certificate.assignments.length}</dd></div>
      </dl>
      <details><summary>Input fingerprints</summary><pre>{JSON.stringify(certificate.input_fingerprints, null, 2)}</pre></details>
    </section>
    <section>
      <h3>Replay verification</h3>
      {replay ? <>
        <p className={`replay-result ${replay.reproduced ? 'success' : 'failure'}`}>{replay.reproduced ? 'Certificate reproduced exactly.' : 'Replay diverged from the certificate.'}</p>
        <pre>{JSON.stringify(replay.comparison?.divergences ?? [], null, 2)}</pre>
      </> : <p className="empty-state">Use Replay to rerun the certificate against the current editor inputs.</p>}
    </section>
  </div>
}
