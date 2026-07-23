import type { Diagnostic } from '../types'

export function Diagnostics({ diagnostics }: { diagnostics: Diagnostic[] }) {
  if (!diagnostics.length) return <div className="empty-state">No diagnostics.</div>
  return <div className="diagnostic-list">
    {diagnostics.map((item, index) => <article key={`${item.code}-${index}`} className={`diagnostic ${item.severity}`}>
      <header><strong>{item.code}</strong><span>{item.severity}</span></header>
      <p>{item.message}</p>
      {item.source?.json_path && <code>{item.source.json_path}</code>}
    </article>)}
  </div>
}
